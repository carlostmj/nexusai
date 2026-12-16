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

Registre hash, tamanho, origem e versao. Comece por metadados e analise estatica; execute somente em ambiente isolado/autorizado. Separe observacoes de hipoteses.

APK Analyzer inspeciona recursos e classes DEX; `apksigner` assina e verifica APKs. Qualquer alteração após assinar invalida a assinatura. Apktool documenta decodificação/reconstrução, mas algumas combinações de recursos e pacotes podem não ser recompiláveis.
