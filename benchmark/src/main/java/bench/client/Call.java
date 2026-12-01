package bench.client;

import com.alibaba.fastjson2.JSONObject;
import vip.toby.rpc.annotation.RpcClient;
import vip.toby.rpc.annotation.RpcClientMethod;
import vip.toby.rpc.entity.RpcResult;

@RpcClient(name = "consumer-benchmark", replyTimeout = 3000)
public interface Call {
    @RpcClientMethod RpcResult work(JSONObject request);
}
