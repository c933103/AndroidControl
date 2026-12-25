# macOS HVF Android15 one-vCPU graphics flag contrast, 2026-12-25
Run 51725576835, head 2a05b1f8943f0c9420c5f82df1afbc92d25bd2ae; exact integrated source 6f5d142ecfe6601a9f8f587c696be4cef63143f7. Four same-host pairs with reverse order; identical app and test APK within each pair, across jobs hashes differ. All official artifact SHA256 and CRCs verified:
17827646747 e7087628d4bed12c0740422bd6d1acd6c2e8c50ff9bd9bb82022a0067e5693a2
17827121302 e82122b2b3a21d79fd4e1dc4723bc41862debb305cc2cd2db840153b264b700f
17826911718 f5fb9c2f776af150ce2100cd0c14c96393c8a6e646b4bedb077157c7373ea0ba
17826707305 e14320e20f9a4c1cdf2126185d5f96a4d3cdf0bb1a60befcc6d0b2cbc9e888b5
Actual all eight backend startup logs: gfxstream; Vulkan swiftshader; GLES swangle; ANGLE SwiftShader Subzero 1.3.0. Both requested modes resolve to same actual backend, so not a renderer comparison. Seven media reports failed: AAC/Opus encoder/decoder timeout or configure after Released. One direct control arm lacked report. Both requested modes booted; no original terminal acceptance. Prior CPU-count evidence remains independent. Need genuine supported different backend, verified from emulator output before interpreting; original HVF gate unchanged.
