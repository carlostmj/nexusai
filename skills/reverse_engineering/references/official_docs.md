# Official docs - reverse_engineering

Checked 2026-12-16. Confirm tool and Android-version compatibility before applying examples.

- [NSA Ghidra](https://github.com/NationalSecurityAgency/ghidra)
- [PE format](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format)
- [Android APK Analyzer](https://developer.android.com/studio/debug/apk-analyzer)
- [Android apksigner](https://developer.android.com/tools/apksigner)
- [Android app signing](https://developer.android.com/studio/publish/app-signing)
- [Apktool CLI parameters](https://apktool.org/docs/cli-parameters/)
- [Apktool build guide](https://apktool.org/docs/build/)

## Practical use

Record hash, size, origin, and version. Start with metadata and static analysis; execute only in an isolated/authorized environment. Separate observations from hypotheses. APK Analyzer inspects resources and DEX; `apksigner` signs/verifies APKs. Any post-signing change invalidates the signature. Apktool supports decoding/rebuilding, but some package/resource combinations cannot be rebuilt.
