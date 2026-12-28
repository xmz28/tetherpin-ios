# TetherPin iOS 本机原型

在 iPhone 本机运行的外设定位实验，最低部署目标为 iOS 17。打开 `TetherPin.xcodeproj` 后选用自己的开发团队和 iPhone 真机构建。

- 在地图上选点。点左上角定位图标可查看手机当前坐标附近的地图。
- 首次用「检测配件通道」确认本机 iAP2 端点可建立链路。该检测在鉴权前结束。
- 若有获授权的 MFi-v3 测试身份，用右上角钥匙按钮同时选择 DER 格式的 `.p7b` 证书和对应的 DER PKCS#8 `.pk8` 私钥，或 CarWithin 导出的 97 字节 X9.63 `.x963` 私钥。App 验证这两个文件匹配，身份只保存在当前进程内，重开后需要重新选择。
- 点「开始定位」，允许精确位置。界面分别显示链路确认和系统是否采用目标位置。点「停止并恢复」后，App 会发送无效定位并重置配件链路，再等待手机提供新的位置。
- 地图和权限界面可用模拟器检查。本机配件鉴权、定位与恢复需要在真机验证。

iOS 目录按 AGPL-3.0-only 授权。[`Vendor/Reloc`](Vendor/Reloc) 的传输、iAP2、鉴权和 NMEA 代码来自 [Reloc](https://github.com/Reukix/Reloc/tree/0c96a84209c8ab3b3b62ea28e77676d5539c9dd0)（Reukix）。NMEA 文件保留了配件描述和坐标报文部分。虚拟配件传输的错误提示已改为原型内的简体中文。会话设计也参考了 [CarWithin 本机配件传输](https://github.com/xmz28/CarWithin/blob/ffc00a1409a19f1339804aefcafa33602ce229ad/App/DirectAccessoryTransport.m)。项目原有 Windows 目录遵循根目录的 GPL-3.0 许可证。
