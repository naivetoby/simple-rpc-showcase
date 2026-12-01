package bench.client;

import com.alibaba.fastjson2.JSONObject;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.locks.LockSupport;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import vip.toby.rpc.annotation.EnableSimpleRpc;
import vip.toby.rpc.entity.RpcMode;

@SpringBootApplication
@EnableSimpleRpc(mode = RpcMode.RPC_CLIENT_AUTO_SCANNER)
public class Load {
    static final int WARM = 15, HOT = 90;
    static final int WORK_MS = Integer.getInteger("bench.work.ms");
    static final int BASE_RATE = 5000 / WORK_MS, HOT_RATE = 20000 / WORK_MS;
    static final int TOTAL = BASE_RATE * WARM + HOT_RATE * HOT;

    public static void main(String[] args) throws Exception {
        try (var context = SpringApplication.run(Load.class, args);
             var pool = Executors.newVirtualThreadPerTaskExecutor()) {
            var rpc = context.getBean(Call.class);
            int shard = Integer.getInteger("bench.shard"), shards = Integer.getInteger("bench.shards");
            int probe = -1 - shard;
            if (rpc.work(JSONObject.of("id", probe)).getIntResult(1) != probe) {
                throw new IllegalStateException("Initial echo failed");
            }
            var slots = new Semaphore(1800);
            var done = new CountDownLatch((TOTAL + shards - 1 - shard) / shards);
            System.out.println("READY");
            var barrier = Path.of(System.getProperty("bench.barrier"));
            while (!Files.exists(barrier)) Thread.sleep(50);
            long epoch = Long.parseLong(Files.readString(barrier).trim());
            long origin = System.nanoTime() + (epoch - System.currentTimeMillis()) * 1_000_000L;
            System.out.println("BASE," + epoch + "," + WARM + "," + HOT);
            for (int i = shard; i < TOTAL; i += shards) {
                int id = i;
                long target = origin + (i < WARM * BASE_RATE ? i * 1_000_000_000L / BASE_RATE
                    : WARM * 1_000_000_000L + (i - WARM * BASE_RATE) * 1_000_000_000L / HOT_RATE);
                long remaining;
                while ((remaining = target - System.nanoTime()) > 0) LockSupport.parkNanos(remaining);
                if (!slots.tryAcquire()) {
                    System.out.println("SKIP," + id);
                    done.countDown();
                    continue;
                }
                pool.execute(() -> {
                    long start = System.nanoTime();
                    String outcome = "error";
                    try {
                        var reply = rpc.work(JSONObject.of("id", id));
                        outcome = reply.getIntResult(-2) == id ? "ok" :
                            reply.getStatusCode() == 504 ? "timeout" : "invalid_reply";
                    } catch (Exception ex) {
                        Throwable cause = ex;
                        while (cause.getCause() != null && cause != cause.getCause()) cause = cause.getCause();
                        outcome = "error:" + cause.getClass().getSimpleName();
                    } finally {
                        long end = System.nanoTime();
                        System.out.println("RESP," + id + "," + (start - origin) / 1000 + "," +
                            (end - origin) / 1000 + "," + outcome);
                        slots.release();
                        done.countDown();
                    }
                });
            }
            if (!done.await(30, TimeUnit.SECONDS)) throw new IllegalStateException("Outstanding calls after drain");
        }
    }
}
