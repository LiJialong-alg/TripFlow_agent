"""财务 MCP。启动命令：python -m mcp_servers.finance"""

from typing import Annotated, Literal

from pydantic import Field

from .common import Query, TRIP_NO, Text, build_server


FIELDS = {
    "employee_id": (Annotated[int, Field(gt=0)], "员工工号，正整数"),
    "job_level": (Annotated[str, Field(pattern=r"^P[3-9]$")], "职级 P3～P9，字母大写"),
    "city": (Text, "差旅标准适用的目的城市，例如上海"),
    "department": (Text, "部门全名，例如研发部、销售部"),
    "year": (Annotated[int, Field(ge=2000, le=2100)], "四位年度，例如 2027"),
    "trip_no": TRIP_NO,
    "status": (Literal["待出发", "出差中", "待报销", "审核中", "已报销"],
               "行程状态，待出发、出差中、待报销、审核中或已报销"),
}

# 可按职级查标准，也可传工号，由本库 employees 查出对应职级。
# 职级和工号至少给出一个，避免返回与申请人无关的标准。
POLICY = """
    SELECT c.city, c.tier, p.job_level, p.hotel_limit, p.train_class, p.flight_class,
           p.meal_allowance, p.local_allowance,
           p.meal_allowance + p.local_allowance AS daily_allowance
    FROM city_tiers c JOIN travel_policies p ON p.tier = c.tier
    WHERE c.city = %(city)s
      AND (%(job_level)s IS NULL OR p.job_level = %(job_level)s)
      AND (%(employee_id)s IS NULL OR p.job_level = (
          SELECT job_level FROM employees WHERE id = %(employee_id)s
      ))
"""
EMPLOYEE = """
    SELECT e.id AS employee_id, e.name, e.job_level, e.office_city, d.name AS department
    FROM employees e JOIN departments d ON d.id = e.department_id
    WHERE e.id = %(employee_id)s
"""
BUDGET = """
    SELECT d.name AS department, b.budget_year, b.total_amount, b.used_amount, b.reserved_amount,
           b.total_amount - b.used_amount - b.reserved_amount AS available_amount
    FROM budgets b JOIN departments d ON d.id = b.department_id
    WHERE d.name = %(department)s AND b.budget_year = %(year)s
"""
# 同一个模板支持按单号查费用、按工号查行程。出差总额直接读取数据库生成列。
TRIPS = """
    SELECT trip_no, employee_id, origin, destination, start_date, end_date, purpose, status,
           hotel_amount, traffic_amount, allowance, total_amount
    FROM trips
    WHERE (%(trip_no)s IS NULL OR trip_no = %(trip_no)s)
      AND (%(employee_id)s IS NULL OR employee_id = %(employee_id)s)
      AND (%(city)s IS NULL OR destination = %(city)s)
      AND (%(status)s IS NULL OR status = %(status)s)
      AND (%(year)s IS NULL OR YEAR(start_date) = %(year)s)
    ORDER BY start_date DESC, trip_no LIMIT 50
"""
QUERIES = {
    "policy": Query("查询差旅标准、住宿上限、席别及每日补贴，需职级或工号",
                    POLICY, ("city",), ("job_level", "employee_id")),
    "employee": Query("查员工职级和所属部门", EMPLOYEE, ("employee_id",)),
    "budget": Query("查部门年度差旅预算及可用余额", BUDGET, ("department", "year")),
    "trip": Query("按出差单号查费用明细和报销状态", TRIPS, ("trip_no",), ("employee_id",)),
    "trips": Query("按工号查员工行程和费用", TRIPS, ("employee_id",), ("city", "status", "year")),
}


def check(values):
    if "job_level" in values and not (values["job_level"] or values.get("employee_id")):
        raise ValueError("请提供职级 job_level 或员工工号 employee_id。")


mcp = build_server("finance", QUERIES, FIELDS, check)

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
