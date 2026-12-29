# TetherPin iOS 1.0.0

在 iPhone 本机测试固定位置。最低部署版本 iOS 17，实际兼容性取决于系统配件接口。开发版在 iOS 27.2.1 上测试通过。

## 安装与使用

1. 从 [iOS 发布页](https://github.com/xmz28/tetherpin-ios/releases/tag/ios-v1.0.0) 下载未签名 IPA，自行签名安装。包内的共享配件证书和私钥可以被提取，签名安装仍需要自己的开发签名。
2. 允许精确定位，点选地图，点「开始定位」。大陆地图选点自动转换为 WGS-84，运行时可点地图换点。
3. 点波形图标查看系统实测、模拟 GPS 参数和协议日志。链路确认只表示已收到数据，是否生效请看定位来源和目标误差。若位置迟迟未更新，按「刷新定位」提示操作。
4. 点「停止并恢复」，等待「已恢复手机定位」。如未确认，重新请求定位并在苹果地图核对。

## 从源码构建

用 Xcode 打开 TetherPin.xcodeproj，选择开发团队和 iPhone。若标识符不可用，改为自己的 Bundle ID。源码不含配件凭据。未加载身份时可以检测配件通道，测试到链路握手为止。

使用经授权的 MFi-v3 测试身份时，点钥匙同时选择 DER PKCS#7 证书（.p7b）和匹配的 DER PKCS#8（.pk8）或 97 字节 X9.63（.x963）私钥。手动导入的身份仅保留到进程结束。若将 certificate.p7b 和 identity.pk8 放在 TetherPin 子目录，Xcode 会将其作为资源打包，启动时自动加载。

## 许可与来源

iOS 目录按 AGPL-3.0-only 授权。[`Vendor/Reloc`](Vendor/Reloc) 的传输、iAP2、鉴权和 NMEA 代码来自 [Reloc](https://github.com/Reukix/Reloc/tree/0c96a84209c8ab3b3b62ea28e77676d5539c9dd0)（Reukix）。NMEA 文件保留了配件描述和坐标报文部分。虚拟配件传输的错误提示已改为原型内的简体中文。会话设计也参考了 [CarWithin 本机配件传输](https://github.com/xmz28/CarWithin/blob/ffc00a1409a19f1339804aefcafa33602ce229ad/App/DirectAccessoryTransport.m)。项目原有 Windows 目录遵循根目录的 GPL-3.0 许可证。
