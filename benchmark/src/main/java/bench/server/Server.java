package bench.server;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;
import vip.toby.rpc.annotation.EnableSimpleRpc;
import vip.toby.rpc.entity.RpcMode;
import vip.toby.rpc.server.RpcServerHandlerInterceptor;

@SpringBootApplication
@EnableSimpleRpc(mode = RpcMode.RPC_SERVER_AUTO_SCANNER)
public class Server {
    @Bean
    RpcServerHandlerInterceptor interceptor() {
        return new RpcServerHandlerInterceptor() {};
    }

    public static void main(String[] args) {
        SpringApplication.run(Server.class, args);
    }
}
