"""交通 MCP。启动命令：python -m mcp_servers.traffic"""

from datetime import date
from typing import Literal

from .common import Clock, Money, Query, TRIP_NO, Text, build_server


FIELDS = {
    "origin": (Text, "出发城市，例如武汉"),
    "destination": (Text, "到达城市，例如上海"),
    "departure_date": (date, "出发日期 YYYY-MM-DD"),
    "transport_type": (Literal["高铁", "飞机"], "交通方式，高铁或飞机，航班和机票对应飞机"),
    "service_no": (Text, "车次或航班号，例如 G1001"),
    "origin_station": (Text, "出发站或机场名称关键词"),
    "destination_station": (Text, "到达站或机场名称关键词"),
    "seat_class": (Literal["二等座", "一等座", "商务座", "经济舱", "公务舱"],
                   "席别，二等座、一等座、商务座、经济舱或公务舱"),
    "earliest": (Clock, "最早出发时间 HH:MM，含，上午从 00:00 起"),
    "before": (Clock, "出发时间早于 HH:MM，不含，上午截止 12:00"),
    "max_price": (Money, "单张票价格上限，元"),
    "trip_no": TRIP_NO,
    "direction": (Literal["去程", "返程"], "去程或返程，往返都查时省略"),
}

# 日期采用左闭右开区间，以便使用 departure_time 上的索引。只查有余票的班次。
SCHEDULES = """
    SELECT s.id AS schedule_id, s.service_no, s.transport_type, s.carrier,
           a.name AS origin_station, b.name AS destination_station,
           s.departure_time, s.arrival_time, i.seat_class, i.price, i.available_seats
    FROM schedules s JOIN stations a ON a.id = s.origin_id
    JOIN stations b ON b.id = s.destination_id JOIN seat_inventory i ON i.schedule_id = s.id
    WHERE a.city = %(origin)s AND b.city = %(destination)s
      AND s.departure_time >= %(departure_date)s
      AND s.departure_time < DATE_ADD(%(departure_date)s, INTERVAL 1 DAY)
      AND i.available_seats > 0
      AND (%(transport_type)s IS NULL OR s.transport_type = %(transport_type)s)
      AND (%(service_no)s IS NULL OR s.service_no = %(service_no)s)
      AND (%(origin_station)s IS NULL OR LOCATE(%(origin_station)s, a.name) > 0)
      AND (%(destination_station)s IS NULL OR LOCATE(%(destination_station)s, b.name) > 0)
      AND (%(seat_class)s IS NULL OR i.seat_class = %(seat_class)s)
      AND (%(max_price)s IS NULL OR i.price <= %(max_price)s)
      AND (%(earliest)s IS NULL OR TIME(s.departure_time) >= CAST(%(earliest)s AS TIME))
      AND (%(before)s IS NULL OR TIME(s.departure_time) < CAST(%(before)s AS TIME))
    ORDER BY i.price, s.departure_time, s.id LIMIT 50
"""
TICKETS = """
    SELECT t.trip_no, t.direction, s.service_no, s.transport_type,
           a.name AS origin_station, b.name AS destination_station,
           s.departure_time, s.arrival_time, t.seat_class, t.amount, t.status
    FROM tickets t JOIN schedules s ON s.id = t.schedule_id
    JOIN stations a ON a.id = s.origin_id JOIN stations b ON b.id = s.destination_id
    WHERE t.trip_no = %(trip_no)s AND (%(direction)s IS NULL OR t.direction = %(direction)s)
    ORDER BY s.departure_time
"""
QUERIES = {
    "schedules": Query("查询单程高铁或航班、价格和余票", SCHEDULES,
                       ("origin", "destination", "departure_date"),
                       ("transport_type", "service_no", "origin_station", "destination_station",
                        "seat_class", "max_price", "earliest", "before")),
    "tickets": Query("查已订车票或机票", TICKETS, ("trip_no",), ("direction",)),
}


def check(values):
    if "origin" in values and values["origin"] == values["destination"]:
        raise ValueError("出发城市和到达城市不能相同。")
    if values.get("earliest") and values.get("before") and values["earliest"] >= values["before"]:
        raise ValueError("最早出发时间必须早于截止时间。")
    if values.get("seat_class") and values.get("transport_type"):
        train_seat = values["seat_class"] in ("二等座", "一等座", "商务座")
        if train_seat != (values["transport_type"] == "高铁"):
            raise ValueError("席别与交通方式不匹配。")


mcp = build_server("traffic", QUERIES, FIELDS, check)

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
