package showcase.topic.server;

import com.alibaba.fastjson2.JSONObject;
import vip.toby.rpc.annotation.RpcServer;
import vip.toby.rpc.annotation.RpcServerMethod;
import vip.toby.rpc.entity.R;
import vip.toby.rpc.entity.RpcType;

/** Small stateless endpoint demonstrating annotation precedence on all queue types. */
@RpcServer(name = "showcase.explicit", type = {RpcType.SYNC, RpcType.ASYNC, RpcType.DELAY},
    prefetch = 7, threadNum = 1, partitionNum = 2)
public class ExplicitPrefetchServer {
    @RpcServerMethod(allowDuplicate = true)
    public R echo(JSONObject request) {
        return R.okResult(request.getString("id"));
    }
}
