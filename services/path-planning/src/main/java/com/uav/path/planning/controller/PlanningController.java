package com.uav.path.planning.controller;
import com.uav.common.dto.PathPlanningRequest;
import com.uav.path.planning.service.PlanningJobService;
import com.uav.common.script.PythonScriptInvoker;
import jakarta.validation.Valid;
import org.springframework.beans.factory.annotation.Value;
import java.util.Map;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/planning")
public class PlanningController {

    private final PythonScriptInvoker pythonScriptInvoker;
    private final PlanningJobService jobService;

    @Value("${planning.python-script}")
    private String pythonScriptPath;

    public PlanningController(PythonScriptInvoker pythonScriptInvoker,
                              PlanningJobService jobService) {
        this.pythonScriptInvoker = pythonScriptInvoker;
        this.jobService = jobService;
    }

    @PostMapping("/vrptw")
    public Map<String, Object> vrptw(@Valid @RequestBody PathPlanningRequest request) {
        return pythonScriptInvoker.executeAsMap(pythonScriptPath, "vrptw", toParams(request));
    }

    @PostMapping("/astar")
    public Map<String, Object> astar(@Valid @RequestBody PathPlanningRequest request) {
        return pythonScriptInvoker.executeAsMap(pythonScriptPath, "astar", toParams(request));
    }

    @PostMapping("/dwa")
    public Map<String, Object> dwa(@Valid @RequestBody PathPlanningRequest request) {
        return pythonScriptInvoker.executeAsMap(pythonScriptPath, "dwa", toParams(request));
    }

    @PostMapping("/full")
    public Map<String, Object> full(@Valid @RequestBody PathPlanningRequest request) {
        return pythonScriptInvoker.executeAsMap(pythonScriptPath, "full", toParams(request));
    }

    /** P4-4：提交批任务（异步执行，返回 jobId 供轮询）。 */
    @PostMapping("/jobs")
    public Map<String, Object> submitJob(@Valid @RequestBody PathPlanningRequest request) {
        String algorithm = request.getAlgorithm() == null ? "full" : request.getAlgorithm();
        return jobService.submit(toParams(request), algorithm);
    }

    /** P4-4：查询批任务状态（SUBMITTED/RUNNING/SUCCEEDED/FAILED）。 */
    @GetMapping("/jobs/{jobId}")
    public Map<String, Object> getJob(@PathVariable String jobId) {
        Map<String, Object> job = jobService.get(jobId);
        if (job == null) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "job not found: " + jobId);
        }
        return job;
    }

    private Map<String, Object> toParams(PathPlanningRequest request) {
        // ★ 2026-11-28：忠实透传 + 键名规范化（Python 侧读的是 snake_case：
        //   drones / tasks / weather_data / obstacles / no_fly_zones）。
        Map<String, Object> params = new java.util.HashMap<>();
        params.put("algorithm", request.getAlgorithm());
        params.put("drones", request.getDrones());
        params.put("tasks", request.getTasks());
        params.put("weather_data", request.getWeatherData());
        params.put("constraints", request.getConstraints());
        params.put("obstacles", request.getObstacles() != null ? request.getObstacles() : java.util.List.of());
        params.put("no_fly_zones", request.getNoFlyZones() != null ? request.getNoFlyZones() : java.util.List.of());
        params.put("start", request.getStart());
        params.put("goal", request.getGoal());
        params.put("current_pose", request.getCurrentPose());
        params.values().removeIf(java.util.Objects::isNull);
        return params;
    }
}
