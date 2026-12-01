package bench.client;

import bench.Settings;
import com.alibaba.fastjson2.JSONObject;
import vip.toby.rpc.annotation.RpcClient;
import vip.toby.rpc.annotation.RpcClientMethod;
import vip.toby.rpc.entity.RpcResult;

@RpcClient(name = Settings.NAME, replyTimeout = 2 * Settings.TTL)
public interface Call {
    @RpcClientMethod RpcResult work(JSONObject request);
}
