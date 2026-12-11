# 验证记录

2026-12-11，RecentsLab 0.1.0。结论分别记录资源、绑定和交互。当前发布范围只包含诊断。

## PHK110 · ColorOS 16 · Android 16

KernelSU 3.3.1 接受了探测 ZIP，文件进入待生效目录。安装前从临时目录执行，安装后从 KernelSU 待生效目录执行。逐个比对文件一致，启动 ID 未改变，SELinux 为 Enforcing。未执行重新开机后的管理器加载验收。

| 指标 | 安装前 | 安装后 |
| --- | --- | --- |
| HOME | 独立第三方桌面 | 同一组件 |
| 资源和任务管理器 | 原厂 RecentsActivity | 同一组件 |
| SystemUI 代理 | 原厂 Quickstep 已连接 | 同一组件、同一用户 |
| 最近任务界面、切回应用、上滑回家 | 未操作 | 未操作 |

以下是隐去用户桌面包名和完整构建指纹的实测输出节选。

```text
recents=com.android.launcher/com.android.quickstep.RecentsActivity
framework=com.android.launcher/com.android.quickstep.RecentsActivity
bound_component=com.android.launcher/com.android.quickstep.RecentsActivity
quickstep_package=com.android.launcher
bound_user=0
isConnected=true
mBound=true
binding=connected
system_service=com.android.launcher/com.android.quickstep.TouchInteractionService
preference=auto
selected=coloros16
```

在安装目录调用切换入口返回 `blocked=read-only-build`。未替换原厂组件，未改变默认桌面。ColorOS 没有获准切换的构建。

## 云端 Android 16 AOSP

[第一次完成启动和快照加载的记录](https://github.com/LIghtJUNction/RecentsLab/actions/runs/48701124002) 使用 `system-images;android-36;default;x86_64`。原厂 HOME 和 Recents 都属于 Launcher3。框架已采用 `com.android.launcher3/com.android.quickstep.RecentsActivity`。首次探测未读到 SystemUI 的直接绑定证据。

只找到了一个系统级 Quickstep 提供方，未发现 Magisk CLI。该镜像缺少独立 HOME 和第二个预置的系统级 Quickstep 实现，不满足替换实验条件。没有执行切换、切换后的手势测试或禁用后重启恢复。测试替身的 Android 资源覆盖已编译并验签，未在此镜像加载。

[单独验证数据恢复的运行](https://github.com/LIghtJUNction/RecentsLab/actions/runs/48701432502) 收到快照载入成功的响应，随后等待 Android 就绪超时。此轮未确认临时标记已被清除，不能据此判定恢复成功。

## 自动化

[云端构建和 19 项测试](https://github.com/LIghtJUNction/RecentsLab/actions/runs/48701501543) 包括打包内容、历史代理名、断开连接、用户不匹配、拒绝真机、候选冲突、错误目标、快照标记、覆盖校验和失败恢复。合成测试只检查程序分支。安装到 PHK110 的 ZIP 与云端构建的探测 ZIP 哈希相同。

```text
860b844bca6d349925c5c0677144a48dfc5ad200d2ad0f3e8264ccfa5a9ddf1a  RecentsLab-0.1.0-probe.zip
```
