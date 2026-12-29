"""交通子 Agent。区分当前可售票价与订单实际支付的票价。"""

from .server import serve


def render(data):
    params, rows = data["params"], data["rows"]
    if not rows:
        return "没有查到符合条件的交通记录，请核对路线、出发日期或出差单号。"
    booked = data["query_type"] == "tickets"
    if booked:
        title = f"出差单 {params['trip_no']} 查到 {len(rows)} 张票。"
    else:
        title = (f"{params['departure_date']} 从{params['origin']}到{params['destination']}，"
                 f"找到 {len(rows)} 个有余票的选项，按票价从低到高排列。")
    lines = [title]
    for i, r in enumerate(rows, 1):
        line = (f"{i}. {r.get('direction', '')}{r['transport_type']} {r['service_no']}，"
                f"{r['departure_time']} 从{r['origin_station']}出发，"
                f"{r['arrival_time']} 抵达{r['destination_station']}，{r['seat_class']}。")
        if booked:
            line += f"实付 {r['amount']} 元，{r['status']}。"
        else:
            line += f"票价 {r['price']} 元，余 {r['available_seats']} 张。"
        lines.append(line)
    return "\n".join(lines)


if __name__ == "__main__":
    serve("traffic", "交通助手", "查询高铁、航班、席别票价、余票和已订票务。", render)
