package bench.server;

import org.springframework.beans.factory.annotation.Value;
import com.alibaba.fastjson2.JSONObject;
import vip.toby.rpc.annotation.RpcServer;
import vip.toby.rpc.annotation.RpcServerMethod;
import vip.toby.rpc.entity.R;

@RpcServer(name = "consumer-benchmark", xMessageTTL = 1500, threadNum = 10)
public class Slow {
    private final int workMs;

    public Slow(@Value("${bench.work.ms:50}") int workMs) {
        this.workMs = workMs;
    }

    @RpcServerMethod(allowDuplicate = true)
    public R work(JSONObject request) throws InterruptedException {
        int id = request.getIntValue("id");
        if (id < 0) {
            System.out.println("PROBE," + id + "," + Thread.currentThread().isVirtual() + "," + workMs);
        }
        long start = System.nanoTime();
        Thread.sleep(workMs);
        long workUs = (System.nanoTime() - start) / 1000;
        System.out.println("DONE," + id + "," + System.currentTimeMillis() + "," + workUs);
        return R.okResult(id);
    }
}
