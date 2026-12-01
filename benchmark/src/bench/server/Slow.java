package bench.server;

import bench.Settings;
import com.alibaba.fastjson2.JSONObject;
import vip.toby.rpc.annotation.RpcServer;
import vip.toby.rpc.annotation.RpcServerMethod;
import vip.toby.rpc.entity.R;

@RpcServer(name = Settings.NAME, xMessageTTL = Settings.TTL, threadNum = 10)
public class Slow {
    @RpcServerMethod(allowDuplicate = true)
    public R work(JSONObject request) throws InterruptedException {
        int id = request.getIntValue("id");
        Thread.sleep(50);
        System.out.println("DONE," + id + "," + System.currentTimeMillis());
        return R.okResult(id);
    }
}
