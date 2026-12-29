-- MySQL 8.0。只在首次初始化时执行，遇到同名表会报错，不删除已有数据。
-- 所有金额以人民币元计，日期和时间按北京时间记录。
-- 三库通过 trip_no（出差单号）关联，不设置跨库外键，便于各 MCP 独立访问。
SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS hotel_db CHARACTER SET utf8mb4;
CREATE DATABASE IF NOT EXISTS traffic_db CHARACTER SET utf8mb4;
CREATE DATABASE IF NOT EXISTS finance_db CHARACTER SET utf8mb4;

USE hotel_db;
CREATE TABLE hotels (
    id INT PRIMARY KEY,
    name VARCHAR(80) NOT NULL UNIQUE,
    city VARCHAR(20) NOT NULL,
    district VARCHAR(30) NOT NULL COMMENT '行政区',
    landmark VARCHAR(40) NOT NULL COMMENT '附近地标或交通枢纽',
    distance_m INT NOT NULL COMMENT '到地标的距离（米）',
    address VARCHAR(100) NOT NULL,
    star_level TINYINT NOT NULL CHECK (star_level BETWEEN 1 AND 5),
    rating DECIMAL(2,1) NOT NULL CHECK (rating BETWEEN 0 AND 5),
    has_parking BOOLEAN NOT NULL,
    INDEX idx_city (city, district, star_level)
) COMMENT '酒店基本资料';

CREATE TABLE room_types (
    id INT PRIMARY KEY,
    hotel_id INT NOT NULL,
    name VARCHAR(30) NOT NULL,
    area_sqm INT NOT NULL COMMENT '面积（平方米）',
    breakfast_count TINYINT NOT NULL COMMENT '每日含早餐份数',
    room_count INT NOT NULL CHECK (room_count > 0),
    UNIQUE (hotel_id, name),
    FOREIGN KEY (hotel_id) REFERENCES hotels(id)
) COMMENT '每家酒店的房型及总房量';

CREATE TABLE room_inventory (
    room_type_id INT NOT NULL,
    stay_date DATE NOT NULL COMMENT '入住当晚日期，不含退房日',
    price DECIMAL(10,2) NOT NULL CHECK (price > 0),
    available_rooms INT NOT NULL CHECK (available_rooms >= 0),
    PRIMARY KEY (room_type_id, stay_date),
    FOREIGN KEY (room_type_id) REFERENCES room_types(id)
) COMMENT '每日房价和剩余可售间数';

CREATE TABLE hotel_orders (
    trip_no VARCHAR(20) PRIMARY KEY COMMENT '每次出差一张住宿订单',
    room_type_id INT NOT NULL,
    check_in DATE NOT NULL,
    check_out DATE NOT NULL,
    total_amount DECIMAL(10,2) NOT NULL COMMENT '各晚房价之和',
    status ENUM('已预订','入住中','已退房') NOT NULL,
    CHECK (check_out > check_in),
    FOREIGN KEY (room_type_id) REFERENCES room_types(id)
) COMMENT '企业住宿订单';

USE traffic_db;
CREATE TABLE stations (
    id INT PRIMARY KEY,
    city VARCHAR(20) NOT NULL,
    name VARCHAR(50) NOT NULL UNIQUE,
    type ENUM('高铁站','机场') NOT NULL,
    INDEX idx_city (city, type)
) COMMENT '出发和到达站点';

CREATE TABLE schedules (
    id INT PRIMARY KEY,
    service_no VARCHAR(12) NOT NULL COMMENT '车次或航班号',
    transport_type ENUM('高铁','飞机') NOT NULL,
    carrier VARCHAR(30) NOT NULL COMMENT '承运方',
    origin_id INT NOT NULL,
    destination_id INT NOT NULL,
    departure_time DATETIME NOT NULL,
    arrival_time DATETIME NOT NULL,
    UNIQUE (service_no, departure_time),
    INDEX idx_route (origin_id, destination_id, departure_time),
    FOREIGN KEY (origin_id) REFERENCES stations(id),
    FOREIGN KEY (destination_id) REFERENCES stations(id),
    CHECK (origin_id <> destination_id AND arrival_time > departure_time)
) COMMENT '具体日期的直达班次';

CREATE TABLE seat_inventory (
    schedule_id INT NOT NULL,
    seat_class VARCHAR(16) NOT NULL COMMENT '高铁座席或航班舱位',
    price DECIMAL(10,2) NOT NULL CHECK (price > 0),
    capacity INT NOT NULL COMMENT '本班次该席别投放票数',
    available_seats INT NOT NULL,
    CHECK (available_seats BETWEEN 0 AND capacity),
    PRIMARY KEY (schedule_id, seat_class),
    FOREIGN KEY (schedule_id) REFERENCES schedules(id)
) COMMENT '各班次票价及余票';

CREATE TABLE tickets (
    trip_no VARCHAR(20) NOT NULL,
    direction ENUM('去程','返程') NOT NULL,
    schedule_id INT NOT NULL,
    seat_class VARCHAR(16) NOT NULL,
    amount DECIMAL(10,2) NOT NULL COMMENT '出票时票价',
    status ENUM('已出票','已使用') NOT NULL,
    PRIMARY KEY (trip_no, direction),
    FOREIGN KEY (schedule_id, seat_class) REFERENCES seat_inventory(schedule_id, seat_class)
) COMMENT '每张出差单对应往返两张票';

USE finance_db;
CREATE TABLE departments (
    id INT PRIMARY KEY,
    name VARCHAR(32) NOT NULL UNIQUE
) COMMENT '企业部门';

CREATE TABLE employees (
    id INT PRIMARY KEY COMMENT '员工工号',
    name VARCHAR(32) NOT NULL COMMENT '模拟姓名',
    department_id INT NOT NULL,
    job_level VARCHAR(8) NOT NULL COMMENT '员工职级，如 P5',
    office_city VARCHAR(20) NOT NULL,
    FOREIGN KEY (department_id) REFERENCES departments(id)
) COMMENT '差旅人员';

CREATE TABLE city_tiers (
    city VARCHAR(20) PRIMARY KEY,
    tier CHAR(1) NOT NULL COMMENT '公司内部差旅城市分档 A/B/C'
) COMMENT '按住宿成本划分城市';

CREATE TABLE travel_policies (
    job_level VARCHAR(8) NOT NULL,
    tier CHAR(1) NOT NULL,
    hotel_limit DECIMAL(10,2) NOT NULL COMMENT '每人每晚住宿上限',
    train_class VARCHAR(16) NOT NULL COMMENT '允许的最高高铁座席',
    flight_class VARCHAR(16) NOT NULL COMMENT '允许的最高飞机舱位',
    meal_allowance DECIMAL(10,2) NOT NULL COMMENT '每日餐补',
    local_allowance DECIMAL(10,2) NOT NULL COMMENT '每日市内交通补贴',
    PRIMARY KEY (job_level, tier)
) COMMENT '按职级和城市分档制定的模拟差旅标准';

CREATE TABLE budgets (
    department_id INT NOT NULL,
    budget_year SMALLINT NOT NULL,
    total_amount DECIMAL(12,2) NOT NULL,
    used_amount DECIMAL(12,2) NOT NULL COMMENT '已报销金额',
    reserved_amount DECIMAL(12,2) NOT NULL COMMENT '未报销行程占用的预算',
    CHECK (used_amount + reserved_amount <= total_amount),
    PRIMARY KEY (department_id, budget_year),
    FOREIGN KEY (department_id) REFERENCES departments(id)
) COMMENT '按出发年份归集部门差旅预算';

CREATE TABLE trips (
    trip_no VARCHAR(20) PRIMARY KEY,
    employee_id INT NOT NULL,
    origin VARCHAR(20) NOT NULL,
    destination VARCHAR(20) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    purpose VARCHAR(48) NOT NULL,
    status ENUM('待出发','出差中','待报销','审核中','已报销') NOT NULL,
    hotel_amount DECIMAL(10,2) NOT NULL,
    traffic_amount DECIMAL(10,2) NOT NULL,
    allowance DECIMAL(10,2) NOT NULL COMMENT '出差自然天数乘以每日餐补及交通补贴',
    total_amount DECIMAL(10,2) GENERATED ALWAYS AS
        (hotel_amount + traffic_amount + allowance) STORED,
    CHECK (end_date > start_date AND origin <> destination),
    INDEX idx_employee_date (employee_id, start_date),
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (origin) REFERENCES city_tiers(city),
    FOREIGN KEY (destination) REFERENCES city_tiers(city)
) COMMENT '出差行程与费用汇总';
