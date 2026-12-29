"""财务子 Agent。直接引用数据库计算的补贴、可用预算和出差总额，避免模型改写数字。"""

from .server import serve


def render(data):
    kind, rows = data["query_type"], data["rows"]
    if not rows:
        return "没有查到符合条件的财务记录，请核对工号、出差单号或其他查询条件。"
    r = rows[0]
    if kind == "employee":
        return (f"工号 {r['employee_id']} 对应{r['name']}，所属部门为{r['department']}，"
                f"职级 {r['job_level']}，常驻{r['office_city']}。")
    if kind == "policy":
        return (f"{r['job_level']} 员工前往{r['city']}（{r['tier']} 类城市），"
                f"住宿上限为每人每晚 {r['hotel_limit']} 元。高铁最高可乘{r['train_class']}，"
                f"飞机最高可乘{r['flight_class']}。每日餐补 {r['meal_allowance']} 元，"
                f"市内交通补贴 {r['local_allowance']} 元，每日合计 {r['daily_allowance']} 元。")
    if kind == "budget":
        return (f"{r['department']} {r['budget_year']} 年差旅预算共 {r['total_amount']} 元，"
                f"已报销 {r['used_amount']} 元，已占用未报销 {r['reserved_amount']} 元，"
                f"还可使用 {r['available_amount']} 元。")
    lines = [f"工号 {r['employee_id']} 查到 {len(rows)} 条差旅行程。"]
    for item in rows:
        lines.append(f"出差单 {item['trip_no']}，{item['start_date']} 至 {item['end_date']}，"
                     f"从{item['origin']}到{item['destination']}，事由为{item['purpose']}，"
                     f"状态为{item['status']}。住宿 {item['hotel_amount']} 元，"
                     f"交通 {item['traffic_amount']} 元，补贴 {item['allowance']} 元，"
                     f"合计 {item['total_amount']} 元。")
    return "\n".join(lines)


if __name__ == "__main__":
    serve("finance", "财务助手", "查询员工信息、差旅标准、部门预算、费用及报销状态。", render)
