# Simple-RPC Showcase

[Simple-RPC](https://github.com/naivetoby/simple-rpc) 的微服务示例，使用 Java 21、Spring Boot 4.2.0 和 Simple-RPC 3.6.2。HTTP 网关通过 RabbitMQ 向独立的话题服务追加事件。通过查询同一个话题的事件列表，可以比较同步、异步和延迟调用的结果，以及按话题分区后的消费顺序。

## 快速开始

在仓库根目录使用 Docker Compose v2 启动三个容器：`gateway`、`topic-service` 和 `rabbitmq`。两种模式只改变应用镜像；网关和话题服务都通过容器网络连接 `rabbitmq:5672`，宿主机只开放网关 `127.0.0.1:8080`。

### JVM（默认）

```sh
docker compose up -d --build --wait
```

### GraalVM Native Image

选择 `native` 镜像目标。Docker 在 Linux 构建阶段使用 GraalVM JDK 25 编译网关和话题服务，再分别运行两个原生程序：

```sh
APP_MODE=native docker compose up -d --build --wait
```

两种模式择一启动。切换模式前执行 `docker compose down -v`，让下一轮测试从空队列开始。

### 验证调用

网关监听 `127.0.0.1:8080`。服务启动后，向新话题同步追加一个事件，再读取已消费的事件列表：

```sh
url="http://127.0.0.1:8080/topics/demo-$(date +%s)/events"
curl -i -X POST "$url?eventId=first"   # HTTP 200
curl -s "$url"                         # ["first"]
```

再提交一个延迟 3 秒的事件。这次网关立即返回 `202`，事件要等服务端消费后才会出现在列表中：

```sh
curl -i -X POST "$url?eventId=later&mode=delay&delayMs=3000"
# 稍后再次查询
curl -s "$url"                         # 消费完成后：["first","later"]
```

运行完整用例见[构建与测试](#构建与测试)。测试结束后，清理容器、网络和数据卷：

```sh
docker compose down -v
```

## 接口与调用模式

- `GET /topics/{topic}/events`：同步查询已消费的事件 ID，空话题返回 `[]`。
- `POST /topics/{topic}/events`：通过查询参数 `eventId` 指定事件，`mode` 选择投递方式。延迟模式下可指定 `delayMs`（默认 `1000`，范围 `1`–`60000` 毫秒）。

| `mode` | 投递方式 | 成功响应 |
| --- | --- | --- |
| `sync`（默认） | 同步追加，等待服务端结果 | `200` |
| `async` | 提交到异步主队列 | `202` |
| `ordered` | 按 `topic` 投递到异步分区队列 | `202` |
| `delay` | 延迟投递到主队列 | `202` |
| `delayedOrdered` | 延迟投递到 `topic` 对应的分区队列 | `202` |

`202` 只表示已提交，不是消费回执。分区顺序指**同一队列的入队顺序**，不保证跨队列的全局顺序，也不保证延迟消息按发送顺序消费。

服务端按 `(topic, eventId)` 去重。例如，使用默认同步模式重复提交 `first` 会得到 `409`，提交空 `eventId` 会得到 `400`。事件列表和去重记录均保存在单实例内存中，重启后清空。

## 项目结构

项目采用 Maven 多模块布局。`gateway` 和 `topic-service` 是独立的 Spring Boot 应用，只共享 `contracts`，不依赖对方的实现。

| 模块 | 职责 | 源码入口 |
| --- | --- | --- |
| `contracts` | 声明 RPC 客户端、方法别名、分区键和请求 DTO | [客户端接口](contracts/src/main/java/showcase/contracts/client/topic) · [TopicEventDTO](contracts/src/main/java/showcase/contracts/entity/topic/TopicEventDTO.java) |
| `gateway` | 接收 HTTP 请求，调用 RPC 接口并转换响应状态 | [TopicController](gateway/src/main/java/showcase/gateway/controller/TopicController.java) · [客户端注册](gateway/src/main/java/showcase/gateway/config/RpcClientConfig.java) |
| `topic-service` | 校验请求、消费事件并提供同步查询 | [TopicServer](topic-service/src/main/java/showcase/topic/server/TopicServer.java) · [去重处理](topic-service/src/main/java/showcase/topic/handler/TopicDuplicateHandler.java) |

## 构建与测试

使用 JDK 21 和 Maven 在本地构建全部模块：

```sh
mvn clean package
```

启动 JVM 或 Native 双端后，使用 Python 3 运行同一套[端到端冒烟测试](scripts/smoke.py)：

```sh
python3 scripts/smoke.py
```

脚本会等待服务就绪，并用独立话题验证五种投递方式、参数校验及重复请求。全部通过时输出：

```text
OK: sync, validation, duplicate, async, partition order, delay and partitioned delay
```

可通过 `SHOWCASE_URL` 指定网关地址。JVM 和 Native CI 还会读取 RabbitMQ 的消费者列表：验证默认预取 `1 / 250 / 250`、应用覆盖 `20 / 13 / 17`、注解显式值 `7`，覆盖主队列及异步、延迟分区队列。

### 同步 RPC 过载测试

`Sync prefetch benchmark` 使用独立的临时 RabbitMQ 和直接调用 RPC 的 JVM 探针，不经过 HTTP。手动触发，或推送到 `bench/prefetch-*` 实验分支触发。统一测试 18 组：处理耗时 `50/20/10 ms` × `prefetch=1/20/250` × `TTL=250/1500 ms`。每组 10 个消费者，回包超时为 TTL 的两倍。先以理论容量的 50% 预热 15 秒，再以 200% 容量过载 90 秒；三档过载流量分别为 `400/1000/2000` 次/秒。五个独立客户端连接共享同一开始时间，避免单连接通道上限干扰较高发起率。

以最后 30 秒的**客户端按时成功回包数/秒**对照服务端完成数/秒。每组 artifact 包含逐秒结果、原始日志及队列采样。超时率和成功 P99 按稳态发起的请求统计；成功吞吐按回包时间统计。`skipped` 表示某个客户端触及 1800 个在途请求的保护线。稳态发起率偏离目标超过 1%、跳过请求或发生请求异常时，汇总标记 `CHECK`；解释结果时还应核对发起调度延迟和实际 handler 耗时。
