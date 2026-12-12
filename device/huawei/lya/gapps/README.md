# Experimental standalone GmsCore for LYA

This experimental configuration is incorporated into the main product, but neither
fully built with Soong nor launched on the phone. It replaces for `lineage_lya_gapps`
exclusively the incompatible GMS - EROFS - APEX by its unchanged, Google-signed APK
and its two XML files. The remaining Google packages remain selected according to the
pinned MindTheGapps phone set.

Source: MindTheGapps/vendor_gapps `822ff6a805533792ae43a9c3f2a159222da22a6f` The newer
Android 17 source does not offer this mode itself. As a template serves the direct
`android_app_import` for `GmsCore` in the official `baklava` source
`9336b2ae858b0a5ca05f07925220face91aadfa7` (Android 16).

After `stage_device.sh` prepare the input **for both variants** before `lunch`: Soong
can also check the sources of unselected modules in Vanilla. The APKs are only written
to the tagged device tree; there is no `proprietary/` in the versioned device tree.
The relative variant for the standard directories:

```sh
python3 scripts/bootstrap_erofs_tools.py \
  --android-source work/android --work-dir work/host-erofs
python3 scripts/prepare_gmscore_standalone.py \
  --android-source work/android \
  --gapps-dir work/android/vendor/gapps \
  --scratch-dir work/gapps-extract \
  --fsck-erofs work/host-erofs/bin/fsck.erofs \
  --tool-provenance work/host-erofs/provenance.json
```

The tool reads two local git blobs, checks their sizes and SHA256, puts the known APEX
together and checks its SHA256. After that, `fsck.erofs` validates/extracts the EROFS
image. Only APK and both XMLs with the documented SHA256 are copied to the output
directory. There is no network access, no APK change, no resigning, and no phone
action. All binaries remain local and are excluded by `.gitignore`. The tool requires
about 0,8 GB temporarily including output. The native bootstrap copies the pinned Git
source content from `external/erofs-utils` at
`abbde14092ad3abd8908b864fa9b04685820577b` into its own working directory and builds
there with `make -j4`. It does not install host packages and does not write to the
Android source tree. Compilers, source archive, commands, runtime limits, and tool
SHA256 are logged; a reused cache is checked. Missing host tools or build errors stop
with a specific log path.

The preparer requests the bootstrap protocol with the appropriate toolhash, checks
separate input and output-/Scratch-Pfade and limits the native extraction to 120
seconds. It verifies both product makefile hashes, all splits, the full APEX and all
three output files. The local `proprietary/provenance.json` contains the hashes and
still calls the runtime test open. Repeated staging with the existing `cp -a` receives
the generated inputs; the preparation script still performs the check before each
build.

The product deliberately does not inherit the upstream GApps makefiles:
`inherit-product` dissolves its package markers later; a subsequent `filter-out`
cannot therefore reliably remove the APEX. Instead, the evaluated full LYA phone
selection is listed locally. A GNU make comparison confirms exactly two distant
modules (`com.google.android.gmssystem.prodvic` and
`allowed_apex_com.google.android.gmssystem.xml`) and a new module `LyaGmsCore`. This
requires the two XML modules. The upstream dummy `PrebuiltGmsCoreVic` is not selected.
Another `TARGET_PRODUCT` is rejected.

Installation locations within GSI:

- `/system/product/priv-app/LyaGmsCore/PrebuiltGmsCoreVic.apk`
- `/system/product/etc/permissions/privapp_allowlist_com.google.android.gmssystem.xml`
- `/system/product/etc/sysconfig/preinstalled_packages_com.google.android.gmssystem.xml`

`preprocessed: true` copies the APK byteidentical. `presigned: true` and deactivated
dexpreopt correspond to the current MTG import practice. The real soong preprocessed
check consisted of alignment, uncompressed JNI libraries and uncompressed DEX files.
No examinations shall be exempted. The additional Privapp list belongs on the same
logical product partition as the APK. It extends the existing 120 GMS grants to 136;
there are no contradictory deny entries in these two GMS blocks. Sysconfig takes over
`SYSTEM`, `FULL` and `PROFILE` unchanged.

MindTheGapps does not provide a Soong licensing module for these blobs; its `LICENSE`
explicitly designates them as proprietary and refers to their authors. Therefore, our
package receives an explicitly empty `default_applicable_licenses` list. It does not
claim an open-source license for Google’s APK, nor does it refer to a non-existent
module. The current Soong license logic allows this empty assignment; the full build
remains the later confirmation. This metadata entry shall not grant any additional
distribution rights.

Before use, the full build must install exactly one `com.google.android.gms`, without
GMS - APEX and without its allowlist. SHA256 and Google signature of the APK in the
finished image must correspond to the extraction values. Subsequently, PackageManager,
actual Privapp grants, SetupWizard, login, Play Store, GMS feature and updates are to
be tested. File format, SDK and the correct signature are not yet followed by a
confirmed Android 17 runtime function. Changing from already established vanilla
/APEX-Systemen is not a tested upgrade path. Play-Integrity-
and Play Protect certification is not guaranteed.

The static check with the GoogleServices Framework is already positive: its current
certificate is the immediate predecessor in GmsCore’s verified v3 rotation chain and
has shared UID and permission clearance. Both apps leave their declared common UID on
a fresh installation to API 37 due to their `sharedUserMaxSdkVersion` values (35
respectively. 36 The synchronized framework code implements this during the initial
scan. The two supplemented XMLs use roots/tags supported by the SystemConfig parser
and matching product directories; no Allow and deny conflicts were found among the
selected MTG and payload XMLs. Full hashes and parser sources are in
`docs/google-apps.md` and `evidence/gapps-payload-20261107/`.
