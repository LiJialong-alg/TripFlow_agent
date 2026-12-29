"""酒店 MCP。启动命令：python -m mcp_servers.hotel"""

from datetime import date
from typing import Annotated

from pydantic import Field

from .common import Money, Query, TRIP_NO, Text, build_server


FIELDS = {
    "city": (Text, "住宿城市，例如上海"),
    "district": (Text, "行政区，例如浦东新区"),
    "landmark": (Text, "附近地标，例如上海虹桥站、陆家嘴"),
    "hotel_name": (Text, "酒店名或品牌关键词"),
    "min_stars": (Annotated[int, Field(ge=1, le=5)], "最低星级，整数 1～5"),
    "parking": (bool, "需要停车场时为 true"),
    "max_distance_m": (Annotated[int, Field(gt=0)], "距指定地标最远多少米，公里换算成米"),
    "check_in": (date, "入住日 YYYY-MM-DD"),
    "check_out": (date, "退房日 YYYY-MM-DD，不计这一晚"),
    "room_type": (Text, "房型关键词，例如双床、大床、套房"),
    "breakfast": (bool, "要求含早餐时为 true"),
    "max_price": (Money, "每晚最高房价，元"),
    "max_total": (Money, "整段住宿的总价上限，元"),
    "trip_no": TRIP_NO,
}

# 酒店资料和可订房型复用相同的地理位置筛选。只有源代码里的固定片段参与拼接。
# LOCATE 按字面量匹配子串，用户输入的百分号不会被当成通配符。
HOTEL_FILTER = """
    h.city = %(city)s
    AND (%(district)s IS NULL OR h.district = %(district)s)
    AND (%(landmark)s IS NULL OR LOCATE(%(landmark)s, h.landmark) > 0)
    AND (%(hotel_name)s IS NULL OR LOCATE(%(hotel_name)s, h.name) > 0)
    AND (%(min_stars)s IS NULL OR h.star_level >= %(min_stars)s)
    AND (%(parking)s IS NULL OR h.has_parking = %(parking)s)
    AND (%(max_distance_m)s IS NULL OR h.distance_m <= %(max_distance_m)s)
"""
HOTELS = """
    SELECT h.id, h.name, h.city, h.district, h.address, h.landmark,
           h.distance_m, h.star_level, h.rating, h.has_parking
    FROM hotels h WHERE
""" + HOTEL_FILTER + " ORDER BY h.rating DESC, h.distance_m, h.id LIMIT 50"

# 同一房型在每个日期只有一行。过滤无房、超价的夜晚后，必须仍覆盖全部入住夜晚。
# 例如 6 日入住、8 日退房，6 日和 7 日都必须符合要求。
ROOMS = """
    SELECT h.name AS hotel_name, h.district, h.address, h.landmark, h.distance_m,
           h.star_level, h.rating, h.has_parking, r.id AS room_type_id, r.name AS room_type,
           r.breakfast_count, MIN(i.available_rooms) AS available_rooms,
           COUNT(*) AS nights, MAX(i.price) AS highest_nightly_price, SUM(i.price) AS total_price
    FROM hotels h JOIN room_types r ON r.hotel_id = h.id
    JOIN room_inventory i ON i.room_type_id = r.id
    WHERE
""" + HOTEL_FILTER + """
    AND i.stay_date >= %(check_in)s AND i.stay_date < %(check_out)s
    AND i.available_rooms > 0
    AND (%(room_type)s IS NULL OR LOCATE(%(room_type)s, r.name) > 0)
    AND (%(breakfast)s IS NULL OR (r.breakfast_count > 0) = %(breakfast)s)
    AND (%(max_price)s IS NULL OR i.price <= %(max_price)s)
    GROUP BY h.id, r.id
    HAVING COUNT(*) = DATEDIFF(%(check_out)s, %(check_in)s)
       AND (%(max_total)s IS NULL OR SUM(i.price) <= %(max_total)s)
    ORDER BY total_price, h.rating DESC, r.id LIMIT 50
"""
ORDER = """
    SELECT o.trip_no, h.name AS hotel_name, h.city, h.address, r.name AS room_type,
           o.check_in, o.check_out, o.total_amount, o.status
    FROM hotel_orders o JOIN room_types r ON r.id = o.room_type_id
    JOIN hotels h ON h.id = r.hotel_id WHERE o.trip_no = %(trip_no)s
"""

LOCATION = ("district", "landmark", "hotel_name", "min_stars", "parking", "max_distance_m")
QUERIES = {
    "hotels": Query("查酒店基本资料，不涉及房型、房价或空房", HOTELS, ("city",), LOCATION),
    "rooms": Query("按日期查询可用房型和价格，入住退房日期缺失时仍选此类型",
                   ROOMS, ("city", "check_in", "check_out"),
                   LOCATION + ("room_type", "breakfast", "max_price", "max_total")),
    "order": Query("按出差单号查住宿订单", ORDER, ("trip_no",)),
}


def check(values):
    if "check_in" in values and values["check_out"] <= values["check_in"]:
        raise ValueError("退房日必须晚于入住日。")
    if values.get("max_distance_m") and not values.get("landmark"):
        raise ValueError("请提供计算距离的地标 landmark。")


mcp = build_server("hotel", QUERIES, FIELDS, check)

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
