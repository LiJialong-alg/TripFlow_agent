"""在空表中生成 TripFlow 演示数据。项目根目录下运行 python -m database.seed。

依赖 python-dotenv 和 PyMySQL。先用管理账号执行 schema.sql。
日期按北京时间计算。班次、价格、姓名和订单均为模拟数据，不可用于真实预订。
"""

import math
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import pymysql

from config import Config


# 固定随机种子，便于在同一日期复现实验。过去 90 天、今天和未来 180 天。
rng = random.Random(20261228)
NOW = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
TODAY = NOW.date()
DATES = [TODAY + timedelta(days=i) for i in range(-90, 181)]

# 每座城市依次配置差旅分档、经纬度、主要铁路站、机场，以及三个商圈。
# 商圈内分别记录行政区、地标、街道，避免生成地标与行政区明显不符的地址。
CITIES = {
    "武汉": ("B", 114.30, 30.59, "武汉站", "武汉天河国际机场",
           ["洪山区 武汉站 白云路", "江汉区 江汉路 中山大道", "武昌区 黄鹤楼 武珞路"]),
    "上海": ("A", 121.47, 31.23, "上海虹桥站", "上海虹桥国际机场",
           ["闵行区 上海虹桥站 申长路", "浦东新区 陆家嘴 世纪大道", "黄浦区 外滩 南京东路"]),
    "北京": ("A", 116.41, 39.90, "北京南站", "北京首都国际机场",
           ["丰台区 北京南站 开阳路", "朝阳区 国贸 建国路", "海淀区 中关村 海淀大街"]),
    "广州": ("A", 113.26, 23.13, "广州南站", "广州白云国际机场",
           ["番禺区 广州南站 汉溪大道", "天河区 珠江新城 花城大道", "越秀区 北京路 中山五路"]),
    "深圳": ("A", 114.06, 22.54, "深圳北站", "深圳宝安国际机场",
           ["龙华区 深圳北站 民塘路", "南山区 科技园 科苑路", "福田区 会展中心 福华路"]),
    "杭州": ("B", 120.16, 30.27, "杭州东站", "杭州萧山国际机场",
           ["上城区 杭州东站 新风路", "西湖区 西湖 曙光路", "滨江区 星光大道 江南大道"]),
    "南京": ("B", 118.80, 32.06, "南京南站", "南京禄口国际机场",
           ["雨花台区 南京南站 玉兰路", "秦淮区 新街口 中山南路", "鼓楼区 湖南路 中山北路"]),
    "成都": ("B", 104.07, 30.57, "成都东站", "成都天府国际机场",
           ["成华区 成都东站 邛崃山路", "锦江区 春熙路 东大街", "武侯区 天府软件园 天府大道"]),
    "重庆": ("B", 106.55, 29.56, "重庆北站", "重庆江北国际机场",
           ["渝北区 重庆北站 泰山大道", "渝中区 解放碑 民权路", "江北区 观音桥 建新北路"]),
    "西安": ("B", 108.94, 34.34, "西安北站", "西安咸阳国际机场",
           ["未央区 西安北站 元朔路", "碑林区 钟楼 南大街", "雁塔区 大雁塔 慈恩路"]),
    "长沙": ("C", 112.94, 28.23, "长沙南站", "长沙黄花国际机场",
           ["雨花区 长沙南站 花侯路", "芙蓉区 五一广场 五一大道", "岳麓区 橘子洲 潇湘中路"]),
    "郑州": ("C", 113.63, 34.75, "郑州东站", "郑州新郑国际机场",
           ["金水区 郑州东站 商鼎路", "二七区 二七广场 德化街", "中原区 碧沙岗 建设路"]),
    "合肥": ("C", 117.23, 31.82, "合肥南站", "合肥新桥国际机场",
           ["包河区 合肥南站 庐州大道", "蜀山区 天鹅湖 怀宁路", "庐阳区 逍遥津 寿春路"]),
    "青岛": ("B", 120.38, 36.07, "青岛北站", "青岛胶东国际机场",
           ["李沧区 青岛北站 环湾路", "市南区 五四广场 香港中路", "崂山区 石老人 海口路"]),
}

# 先在内存中组织关联数据，再按外键顺序分批写入。表字段顺序与 schema.sql 一致。
TABLES = {
    "hotel": ["hotels", "room_types", "room_inventory", "hotel_orders"],
    "traffic": ["stations", "schedules", "seat_inventory", "tickets"],
    "finance": ["departments", "employees", "city_tiers", "travel_policies", "budgets", "trips"],
}
rows = defaultdict(list)
city_rooms = defaultdict(list)
rooms = {}
routes = defaultdict(list)
policies = {}


def demand(day):
    """周末、元旦、春节及五一前后的需求较高，影响价格和剩余库存。"""
    holiday = (day.month, day.day) in [(1, 1), (1, 2), (1, 3), (10, 1), (10, 2)]
    if holiday or (day.month == 5 and day.day <= 5) or "2027-02-01" <= day.isoformat() <= "2027-02-12":
        return 1.32
    return 1.09 if day.weekday() in (4, 5) else 1.0


def remaining(capacity, day):
    """模拟其他旅客已占用的房间或座位，越接近出发日通常剩余越少。"""
    days_left = max(0, (day - TODAY).days)
    sold = rng.uniform(0.48, 1.04) * demand(day) / (1 + min(days_left, 90) / 130)
    return max(0, capacity - round(capacity * sold))


def make_hotels():
    # 每个商圈放置四种不同价位的酒店，同一房型的基准价格保持稳定。
    brands = [("沐晨轻居", 3, 178), ("云栖商旅", 3, 236),
              ("嘉禾庭院", 4, 328), ("澜庭国际", 5, 518)]
    for city, (tier, _, _, _, _, areas) in CITIES.items():
        for area in areas:
            district, landmark, street = area.split()
            for brand, stars, base in brands:
                hotel = len(rows["hotels"]) + 1
                name = f"{brand}酒店（{city}{landmark}店）"
                address = f"{city}市{district}{street}{rng.randint(18, 699)}号"
                rows["hotels"].append((hotel, name, city, district, landmark, rng.randrange(200, 2600, 50),
                                       address, stars, round(rng.uniform(4.0, 4.9), 1), stars > 3))
                for index, room in enumerate(["舒适大床房", "商务双床房", "行政套房"]):
                    rid = len(rows["room_types"]) + 1
                    city_rooms[city].append(rid)
                    count = rng.randint(8, 15) if index == 2 else rng.randint(28, 62)
                    rows["room_types"].append((rid, hotel, room, [23, 29, 52][index] + stars,
                                               [0, 2, 2][index], count))
                    rate = base * {"A": 1.25, "B": 1, "C": 0.87}[tier] * [1, 1.12, 1.78][index]
                    for day in DATES:
                        price = round(rate * demand(day) * rng.uniform(0.94, 1.08))
                        # 订单生成时直接扣减这份列表中的库存，最终写入扣减后的值。
                        item = [rid, day, price, remaining(count, day)]
                        rooms[rid, day] = item
                        rows["room_inventory"].append(item)


def make_traffic():
    # 使用近似地理距离估算时长和票价，常用线路单独指定时长（分钟）及二等座价格。
    popular = {frozenset(pair.split()): values for pair, values in {
        "武汉 上海": (265, 336), "武汉 北京": (255, 520), "武汉 广州": (235, 464),
        "武汉 长沙": (85, 164), "武汉 南京": (185, 218), "北京 上海": (285, 553),
        "上海 杭州": (55, 73), "上海 南京": (85, 135), "广州 深圳": (35, 75),
        "成都 重庆": (95, 154), "北京 青岛": (205, 314),
    }.items()}
    stations = {}
    for city, info in CITIES.items():
        for kind, name in zip(["高铁", "飞机"], info[3:5]):
            sid = len(rows["stations"]) + 1
            stations[city, kind] = sid
            rows["stations"].append((sid, city, name, "高铁站" if kind == "高铁" else "机场"))

    number = 1000
    for origin, (_, x, y, *_) in CITIES.items():
        for dest, (_, lon, lat, *_) in CITIES.items():
            if origin == dest:
                continue
            km = 111 * math.hypot((x - lon) * math.cos(math.radians((y + lat) / 2)), y - lat)
            pair = frozenset([origin, dest])
            modes = []
            if km <= 1200 or pair in popular:
                minutes, price = popular.get(pair, (round(km / 3.25 + 23), round(km * 0.54 + 12)))
                modes.append(("高铁", minutes, price, [("二等座", 1, 520), ("一等座", 1.6, 70), ("商务座", 3.2, 16)]))
            if km >= 650:
                modes.append(("飞机", round(km / 12 + 52), round(330 + km * 0.48),
                              [("经济舱", 1, 156), ("公务舱", 2.5, 12)]))
            for kind, minutes, base, classes in modes:
                # 热门线路加开午间班次，同一线路每天保持相同的编号和发车时间。
                hours = [7, 12, 16] if pair in popular else [8, 16]
                for hour in hours:
                    number += 1
                    code, carrier = ("G", "中国铁路") if kind == "高铁" else rng.choice(
                        [("CA", "中国国航"), ("MU", "东方航空"), ("CZ", "南方航空")])
                    minute = rng.randrange(0, 60, 5)
                    for day in DATES:
                        departure = datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute)
                        arrival = departure + timedelta(minutes=minutes)
                        sid = len(rows["schedules"]) + 1
                        rows["schedules"].append((sid, code + str(number), kind, carrier, stations[origin, kind],
                                                  stations[dest, kind], departure, arrival))
                        fare = base if kind == "高铁" else base * demand(day) * rng.uniform(0.72, 1.18)
                        seats = []
                        for seat, ratio, count in classes:
                            item = [sid, seat, round(fare * ratio), count, remaining(count, day)]
                            rows["seat_inventory"].append(item)
                            seats.append(item)
                        routes[origin, dest, day].append((departure, kind, seats))


def make_finance():
    departments = ["研发部", "销售部", "客户成功部", "产品部", "市场部", "采购部", "财务部", "人力资源部"]
    rows["departments"] = list(enumerate(departments, 1))
    for city, info in CITIES.items():
        rows["city_tiers"].append((city, info[0]))
    for level in range(3, 10):
        for tier, extra in [("A", 150), ("B", 70), ("C", 0)]:
            limit = 250 + (level - 3) * 50 + extra
            train = "商务座" if level >= 9 else "一等座" if level >= 6 else "二等座"
            flight = "公务舱" if level >= 8 else "经济舱"
            policy = (f"P{level}", tier, limit, train, flight, 100, 80 if tier == "A" else 60)
            rows["travel_policies"].append(policy)
            policies[f"P{level}", tier] = policy

    # 固定一名武汉 P5 员工，便于复现武汉到上海的示例查询。
    rows["employees"].append((10001, "林知远", 1, "P5", "武汉"))
    for emp in range(10002, 11201):
        name = (rng.choice("赵钱孙李周吴郑王冯陈张刘杨黄徐朱林何郭罗梁宋唐许邓谢韩曹") +
                rng.choice("晨思嘉文明云泽子晓佳志梓雨一若宇俊博欣") + rng.choice("远涵轩然宁怡琪辉涛静敏悦航豪睿峰婷辰清"))
        dept = rng.choices(range(1, 9), weights=[28, 22, 14, 10, 9, 7, 5, 5])[0]
        level = rng.choices(range(3, 10), weights=[8, 18, 30, 23, 13, 6, 2])[0]
        city = rng.choice(["武汉"] * 6 + ["上海", "北京", "深圳"] * 2 + list(CITIES))
        rows["employees"].append((emp, name, dept, f"P{level}", city))


def select_ticket(origin, dest, day, policy, outbound):
    """在职级允许范围内选票，去程优先早班，返程优先晚班。"""
    options = []
    for departure, kind, seats in routes[origin, dest, day]:
        if (departure.hour < 12) != outbound:
            continue
        highest = policy[3] if kind == "高铁" else policy[4]
        for item in seats:
            if item[4] > 0:
                options.append((departure, item))
            if item[1] == highest:
                break
    return rng.choice(options) if options else None


def make_trips():
    purposes = ["客户需求调研", "项目实施", "产品培训", "供应商走访", "区域业务复盘", "现场验收", "行业展会"]
    spending = defaultdict(lambda: [0, 0])
    for emp, _, dept, level, origin in rows["employees"]:
        # 每人每个时间段最多安排一次出差，避免日期重叠。近期行程比远期预订更密集。
        for offset in [-89, -69, -49, -29, -10, 9, 29, 49, 69]:
            sample = emp == 10001 and offset == 9
            if not sample and rng.random() > (0.66 if offset < 10 else 0.32):
                continue
            dest = "上海" if sample else rng.choice([city for city in CITIES if city != origin])
            start = TODAY + timedelta(days=offset + (0 if sample else rng.randint(0, 12)))
            nights = 2 if sample else rng.choice([1, 2, 2, 2, 3, 3, 4, 5])
            end = start + timedelta(days=nights)
            policy = policies[level, CITIES[dest][0]]
            outbound = select_ticket(origin, dest, start, policy, True)
            inbound = select_ticket(dest, origin, end, policy, False)
            if not outbound or not inbound:
                continue

            # 要求同一房型连续可住，且每晚都满足住宿限额。退房当天不计费。
            candidates = city_rooms[dest]
            for rid in rng.sample(candidates, len(candidates)):
                daily = [rooms[rid, start + timedelta(days=i)] for i in range(nights)]
                if all(item[3] > 0 and item[2] <= policy[2] for item in daily):
                    break
            else:
                continue

            # 只有住宿和往返票均可用时才扣库存、创建订单并计入预算。
            trip = f"TF{start:%Y%m%d}{emp}"
            for item in daily:
                item[3] -= 1
            hotel_cost = sum(item[2] for item in daily)
            hotel_status = "已预订" if start > TODAY else "已退房" if end <= TODAY else "入住中"
            rows["hotel_orders"].append((trip, rid, start, end, hotel_cost, hotel_status))
            traffic_cost = 0
            for direction, (departure, seat) in [("去程", outbound), ("返程", inbound)]:
                seat[4] -= 1
                traffic_cost += seat[2]
                status = "已使用" if departure <= NOW else "已出票"
                rows["tickets"].append((trip, direction, seat[0], seat[1], seat[2], status))
            days_after = (TODAY - end).days
            if start > TODAY:
                status = "待出发"
            elif days_after <= 0:
                status = "出差中"
            elif days_after <= 4:
                status = "待报销"
            elif days_after <= 10:
                status = "审核中"
            else:
                status = "已报销"
            allowance = (nights + 1) * (policy[5] + policy[6])
            rows["trips"].append((trip, emp, origin, dest, start, end, rng.choice(purposes),
                                  status, hotel_cost, traffic_cost, allowance))
            spending[dept, start.year][0 if status == "已报销" else 1] += hotel_cost + traffic_cost + allowance

    for (dept, year), (used, reserved) in spending.items():
        budget = math.ceil((used + reserved) * rng.uniform(1.2, 1.6) / 10000) * 10000
        rows["budgets"].append((dept, year, budget, used, reserved))


def insert_data():
    """三个库都为空才开始写入，防止重复运行污染共用库。"""
    connections = {}
    try:
        for agent, tables in TABLES.items():
            conn = pymysql.connect(**Config.get_db_config(agent), charset="utf8mb4", autocommit=False)
            connections[agent] = conn
            with conn.cursor() as cur:
                for table in tables:
                    cur.execute(f"SELECT 1 FROM `{table}` LIMIT 1")
                    if cur.fetchone():
                        raise RuntimeError(f"{table} 已有数据，停止初始化")

        for agent, tables in TABLES.items():
            with connections[agent].cursor() as cur:
                for table in tables:
                    # trips.total_amount 由数据库计算，插入时排除该列。
                    values = rows[table]
                    fields = ["%s"] * len(values[0])
                    columns = ""
                    if table == "trips":
                        columns = ("(trip_no, employee_id, origin, destination, start_date, end_date, "
                                   "purpose, status, hotel_amount, traffic_amount, allowance)")
                    sql = f"INSERT INTO `{table}` {columns} VALUES ({','.join(fields)})"
                    for start in range(0, len(values), 3000):
                        cur.executemany(sql, values[start:start + 3000])
                    print(f"{table}: {len(values)}", flush=True)
        # 三个连接分别提交。写入中途出错时关闭连接，尚未提交的数据自动回滚。
        for conn in connections.values():
            conn.commit()
    finally:
        for conn in connections.values():
            conn.close()


if __name__ == "__main__":
    make_hotels()
    make_traffic()
    make_finance()
    make_trips()
    insert_data()
