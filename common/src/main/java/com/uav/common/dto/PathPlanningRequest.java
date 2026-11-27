package com.uav.common.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * 路径规划请求。
 *
 * <p>★ 2026-11-28：{@code drones} / {@code tasks} / {@code weatherData} 等字段原为
 * {@code Map<String, Object>}，但 Python 端（{@code three_layer_planner.py} 的 {@code full} 动作）
 * 要求 {@code drones}/{@code tasks} 是**数组**（每个元素带 id/location/demand 等）。
 * 用 Map 接数组会直接反序列化失败 ⇒ 该端点此前不可用。这里改为 {@code Object} 忠实透传，
 * 并在 controller 里把键名规范成脚本要的 snake_case。</p>
 */
public class PathPlanningRequest {

    @NotBlank(message = "规划算法不能为空")
    @Size(max = 50, message = "算法名称最长50字符")
    private String algorithm;

    private Object drones;

    private Object tasks;

    private Object weatherData;

    private Object constraints;

    private Object obstacles;

    private Object noFlyZones;

    /** A* 起点：[x, y]（局部坐标，米） */
    private Object start;

    /** A* 终点：[x, y] */
    private Object goal;

    /** DWA 当前位姿：[x, y, theta] */
    private Object currentPose;

    public PathPlanningRequest() {}

    public String getAlgorithm() { return algorithm; }
    public void setAlgorithm(String algorithm) { this.algorithm = algorithm; }

    public Object getDrones() { return drones; }
    public void setDrones(Object drones) { this.drones = drones; }

    public Object getTasks() { return tasks; }
    public void setTasks(Object tasks) { this.tasks = tasks; }

    public Object getWeatherData() { return weatherData; }
    public void setWeatherData(Object weatherData) { this.weatherData = weatherData; }

    public Object getConstraints() { return constraints; }
    public void setConstraints(Object constraints) { this.constraints = constraints; }

    public Object getObstacles() { return obstacles; }
    public void setObstacles(Object obstacles) { this.obstacles = obstacles; }

    public Object getNoFlyZones() { return noFlyZones; }
    public void setNoFlyZones(Object noFlyZones) { this.noFlyZones = noFlyZones; }

    public Object getStart() { return start; }
    public void setStart(Object start) { this.start = start; }

    public Object getGoal() { return goal; }
    public void setGoal(Object goal) { this.goal = goal; }

    public Object getCurrentPose() { return currentPose; }
    public void setCurrentPose(Object currentPose) { this.currentPose = currentPose; }
}
