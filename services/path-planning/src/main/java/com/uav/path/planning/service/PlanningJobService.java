package com.uav.path.planning.service;

import com.uav.common.script.PythonScriptInvoker;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * P4-4：规划批任务（提交-轮询），避免大任务占用 HTTP 同步请求。
 *
 * <p>POST /api/planning/jobs 提交 → 返回 jobId；GET /api/planning/jobs/{id} 轮询。
 * 状态：SUBMITTED → RUNNING → SUCCEEDED / FAILED。</p>
 */
@Service
public class PlanningJobService {

    private static final Logger log = LoggerFactory.getLogger(PlanningJobService.class);

    private final ExecutorService pool = Executors.newFixedThreadPool(2);
    private final Map<String, Map<String, Object>> jobs = new ConcurrentHashMap<>();
    private final PythonScriptInvoker invoker;
    private final String scriptPath;

    public PlanningJobService(PythonScriptInvoker invoker,
                              @Value("${planning.python-script}") String scriptPath) {
        this.invoker = invoker;
        this.scriptPath = scriptPath;
    }

    public Map<String, Object> submit(Map<String, Object> params, String algorithm) {
        String jobId = UUID.randomUUID().toString();
        Map<String, Object> job = new LinkedHashMap<>();
        job.put("jobId", jobId);
        job.put("status", "SUBMITTED");
        job.put("algorithm", algorithm);
        job.put("submittedAt", Instant.now().toString());
        jobs.put(jobId, job);

        pool.submit(() -> {
            job.put("status", "RUNNING");
            job.put("startedAt", Instant.now().toString());
            long t0 = System.currentTimeMillis();
            try {
                Map<String, Object> result = invoker.executeAsMap(scriptPath, algorithm, params);
                job.put("result", result);
                boolean ok = Boolean.TRUE.equals(result.get("success"));
                job.put("status", ok ? "SUCCEEDED" : "FAILED");
                if (!ok) {
                    job.put("error", result.get("error"));
                }
            } catch (Exception e) {
                job.put("status", "FAILED");
                job.put("error", e.getMessage());
                log.warn("规划任务 {} 失败", jobId, e);
            } finally {
                job.put("finishedAt", Instant.now().toString());
                job.put("elapsedMs", System.currentTimeMillis() - t0);
            }
        });
        return new LinkedHashMap<>(job);
    }

    public Map<String, Object> get(String jobId) {
        Map<String, Object> job = jobs.get(jobId);
        return job == null ? null : new LinkedHashMap<>(job);
    }
}
