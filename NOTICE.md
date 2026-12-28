# Sources and permissions

This project ships original CLI code and a small extract of the translation tooling below. It does not ship a game, a community dictionary, ModLoader, ModI18N or their assets.

## DoL-I18n-CLI

Copyright (c) 2026 102326 and DoL-I18n-CLI contributors. The original code and documentation are distributed under the [MIT License](LICENSE). Upstream components retain their respective notices.

## NumberSir

- [vrelnir_localization at 802b969](https://github.com/NumberSir/vrelnir_localization/tree/802b9699f6f7817f0d95f92ecbb3f5db634ca899/src/extractors) supplies the five Python modules in `dol_i18n/extractors/`. All five are used locally. The compatibility changes for Python 3.9 remove dataclass slots in `base.py` and `javascript.py`. Copyright (c) 2023 Number_Sir. The [complete MIT notice](dol_i18n/extractors/LICENSE) is included with the source, wheel and zipapp.
- The [dictionary pipeline](https://github.com/NumberSir/vrelnir_localization/blob/802b9699f6f7817f0d95f92ecbb3f5db634ca899/src/dict_pipeline.py#L284-L301) informed the path, key and TypeB adapters. The CLI uses an independent occurrence-based alignment algorithm.
- [DoL-I18n-Build at d230276](https://github.com/NumberSir/DoL-I18n-Build/blob/d230276d3f0390986e385a5b924c286769bcab1a/.github/workflows/Build-I18N-Json.yml#L73-L123) and [change_mod_version.js](https://github.com/NumberSir/DoL-I18n-Build/blob/d230276d3f0390986e385a5b924c286769bcab1a/change_mod_version.js) define the reference packaging procedure. The Python adapter implements the version and GameVersion changes offline. The upstream script and JSON5 library are not bundled. [MIT notice](https://github.com/NumberSir/DoL-I18n-Build/blob/d230276d3f0390986e385a5b924c286769bcab1a/LICENSE).

## Compatibility references

- [Lyoko-Jeremie/sugarcube-2-ModLoader at 933b235](https://github.com/Lyoko-Jeremie/sugarcube-2-ModLoader/blob/933b235de5b28187b80eb178c18d0e82b3cd7a3d/src/BeforeSC2/ModLoader.ts#L376-L393) defines name replacement and [earlyload order](https://github.com/Lyoko-Jeremie/sugarcube-2-ModLoader/blob/933b235de5b28187b80eb178c18d0e82b3cd7a3d/src/BeforeSC2/ModLoader.ts#L566-L595). See its [LICENSE](https://github.com/Lyoko-Jeremie/sugarcube-2-ModLoader/blob/933b235de5b28187b80eb178c18d0e82b3cd7a3d/LICENSE) and [LICENSE2](https://github.com/Lyoko-Jeremie/sugarcube-2-ModLoader/blob/933b235de5b28187b80eb178c18d0e82b3cd7a3d/LICENSE2.txt).
- [ModI18N at b4d0e7a](https://github.com/Lyoko-Jeremie/Degrees-of-Lewdity_Mod_i18nMod/blob/b4d0e7a632673d8e1320cb29272231c7286b82f0/src/I18N.ts#L95-L160) defines the observed version and cache path. [TypeB.ts](https://github.com/Lyoko-Jeremie/Degrees-of-Lewdity_Mod_i18nMod/blob/b4d0e7a632673d8e1320cb29272231c7286b82f0/src/TypeB.ts) defines matcher behavior. See its [LICENSE](https://github.com/Lyoko-Jeremie/Degrees-of-Lewdity_Mod_i18nMod/blob/b4d0e7a632673d8e1320cb29272231c7286b82f0/LICENSE) and [LICENSE2](https://github.com/Lyoko-Jeremie/Degrees-of-Lewdity_Mod_i18nMod/blob/b4d0e7a632673d8e1320cb29272231c7286b82f0/LICENSE2.txt).

The static HTML adapter follows [SC2DataInfoCache script boundaries](https://github.com/Lyoko-Jeremie/sugarcube-2-ModLoader/blob/933b235de5b28187b80eb178c18d0e82b3cd7a3d/src/BeforeSC2/SC2DataInfoCache.ts#L247-L275). The diagnostic report uses the loader's [selection API](https://github.com/Lyoko-Jeremie/sugarcube-2-ModLoader/blob/933b235de5b28187b80eb178c18d0e82b3cd7a3d/src/BeforeSC2/Utils.ts#L54-L81) and [dependency check](https://github.com/Lyoko-Jeremie/sugarcube-2-ModLoader/blob/933b235de5b28187b80eb178c18d0e82b3cd7a3d/src/BeforeSC2/DependenceChecker.ts#L88-L158). Local neutral browser experiments used these upstream modules separately. They are not included in CLI distributions.

## Scope

The preceding third-party licenses apply to the corresponding upstream material. Rights to an input game, an existing translation, a mod shell or assets require separate verification. Keep real data and generated packages private unless authorized to share them. This notice grants no additional rights in those materials.
