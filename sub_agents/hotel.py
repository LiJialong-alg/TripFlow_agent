"""酒店子 Agent。把酒店资料、可订房型和订单分别整理成中文。"""

from .server import serve


def render(data):
    kind, params, rows = data["query_type"], data["params"], data["rows"]
    if not rows:
        return "没有查到符合条件的酒店记录，请核对城市、住宿日期或出差单号。"
    if kind == "order":
        r = rows[0]
        return (f"出差单 {r['trip_no']} 的住宿订单{r['status']}。"
                f"入住 {r['hotel_name']}（{r['room_type']}），地址为{r['address']}。"
                f"{r['check_in']} 入住，{r['check_out']} 退房，合计 {r['total_amount']} 元。")
    if kind == "rooms":
        title = (f"{params['city']}，{params['check_in']} 入住、{params['check_out']} 退房，"
                 f"找到 {len(rows)} 个可连续入住的房型，按总价从低到高排列。")
    else:
        title = f"在{params['city']}找到 {len(rows)} 家符合条件的酒店。"
    lines = [title]
    for i, r in enumerate(rows, 1):
        parking = "有停车场" if r["has_parking"] else "无停车场"
        name = r["hotel_name"] if kind == "rooms" else r["name"]
        line = (f"{i}. {name}，{r['star_level']} 星，评分 {r['rating']}。"
                f"{r['address']}，距{r['landmark']} {r['distance_m']} 米，{parking}。")
        if kind == "rooms":
            line += (f"{r['room_type']}，每日含 {r['breakfast_count']} 份早餐，"
                     f"余 {r['available_rooms']} 间，单晚最高 {r['highest_nightly_price']} 元，"
                     f"{r['nights']} 晚合计 {r['total_price']} 元。")
        lines.append(line)
    return "\n".join(lines)


if __name__ == "__main__":
    serve("hotel", "酒店助手", "查询酒店资料、可订房型、住宿价格和住宿订单。", render)
