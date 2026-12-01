package bench.client;

import com.alibaba.fastjson2.JSONObject;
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
    static final int WARM = 15, HOT = 90, TOTAL = 100 * WARM + 400 * HOT;

    public static void main(String[] args) throws Exception {
        try (var context = SpringApplication.run(Load.class, args);
             var pool = Executors.newVirtualThreadPerTaskExecutor()) {
            var rpc = context.getBean(Call.class);
            if (rpc.work(JSONObject.of("id", -1)).getIntResult(-2) != -1) {
                throw new IllegalStateException("Initial echo failed");
            }
            var slots = new Semaphore(1800);
            var done = new CountDownLatch(TOTAL);
            long epoch = System.currentTimeMillis(), origin = System.nanoTime();
            System.out.println("BASE," + epoch + "," + WARM + "," + HOT);
            for (int i = 0; i < TOTAL; i++) {
                int id = i;
                long target = origin + (i < WARM * 100 ? i * 10_000_000L
                    : WARM * 1_000_000_000L + (i - WARM * 100) * 2_500_000L);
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
