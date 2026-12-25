# Files that differ from the round's own

Every other file of the round is here byte for byte. `RESULTS-README.md`, this file and the transcripts' `times.txt` are new. No verdict, count or hand-in was changed.

**Left out: the six held-back protocols.** None of them was drawn, so their files stay private, as `invented/PREREG.md` says.
These are 24 files: six sheets in `invented/tasks/` and 18 files in `invented/pub/stranger/inv/`. `invented/MANIFEST.sha256` has their hashes.
Their ids stay in `candidates.txt`, `POOL.txt`, `SHA256SUMS-pool` and `draw.json`, so that the draw can be checked.

**Left out: what can be made again.** The compiled chip and model, and sigrok's decoders, which are under the GPL.
`judge/setup.sh` fetches the decoders from https://github.com/sigrokproject/libsigrokdecode at commit
`71f451443029322d57376214c330b518efd84f88`.

**Neutral text.** `/work/<protocol>` is the session's folder, `/work/home` the home folder, `/work/python` the Python
installation, `/work/repo` the repository, and `<id>` a session id.

## Transcripts

`transcripts/` and `invented/transcripts/` have one gzip file per session, one JSON record per line. They were not in any hash list. Changed:

- Local paths, session ids and the name of the Python installation are replaced as above. Tool-call ids keep their last eight characters, which the audits use.
- These records are left out: running token estimates, the account's rate limits, and progress ticks.
- These fields are left out: request and session ids, the encrypted signature of each thinking block, a second copy of each tool's
  input (at most with a `cd` to the same folder in front), timing details, and the list of the installation's plugins.

Every message, tool call, tool result, token count and cost is there. The system log of refused file accesses, which also shows other
programs on the machine, is not published.

## Files in the hash lists

The hash is the original's, as in `MANIFEST.sha256` or `HANDINS.sha256`.

| File | Original SHA-256 | What changed |
|---|---|---|
| `README.md` | `cde5fe426169ca879e649ef1e58e2631a95a7794f052732bcc00bf61f6b5678a` | local paths are replaced by neutral ones |
| `results/review.md` | `614d49834c0781f4c3374cf3a8afac9117232cc2cbb3051ab45737ecd2ef05c5` | local paths are replaced by neutral ones |
| `invented/README.md` | `09b3efda233332d34f4f0231a8c709e05ac10d8c1d8d4fe80674d74508c1eca8` | local paths are replaced by neutral ones |
| `invented/pub/stranger/invented/families.txt` | `77f4e93691cc8d2077253a659f2f9b1ef0b7d60d07d5a6ff1eb5298a901082f9` | the six lines that describe a held-back protocol's family are left out |
| `invented/results/dryrun/selfcheck.txt` | `b9998d25e8efbc95b9e1777c1ec83a93e09bb4da9315c8d2eb2394d1fb348b62` | the entries of the six held-back protocols are left out |
| `invented/results/review.md` | `07676c0b6ac6f1d80f2b1ce6ca2025424bd62e7e977a4e9521ca8715b56cd38f` | local paths and the name of the Python installation are replaced by neutral ones |
| `invented/tasks/CHANGES.txt` | `d036f6c37a9feab952809978a994faf4efbddb3f5c1ba773cb083e9b619c97d4` | the entries of the six held-back protocols are left out; the count in line 1 is what `tasks.py` writes without them |
| `results/audit-can.txt` | `fe628452efa86ae8dbdb726adbde219a6ab7ca3b36d6dc23ac3648b121077a3f` | local paths are replaced by neutral ones and session ids by `<id>` |
| `results/audit-em4100.txt` | `0a1e0247b2cd1f702141ebc4b0ed97fd8dbd47cf10419e5accf109a8209b99c8` | local paths are replaced by neutral ones |
| `results/audit-em4305.txt` | `27e64e98dd277476efe073112be330e5f89b8c27697d1958e9d75535b6674bf3` | local paths are replaced by neutral ones and session ids by `<id>` |
| `results/audit-ir_irmp.txt` | `441f16a958cb67700b31c3a41d1d6fb06276db6a4eefbffc1512b7b104f2b240` | local paths are replaced by neutral ones |
| `results/audit-jitter.txt` | `cf600cf6e504bb1b0d3dd1781ea8fc779118d3782cec85de321598d51ca0444a` | local paths are replaced by neutral ones |
| `results/audit-lfast.txt` | `05d6e274f10a2726478f545d1c7dd800625cde2149c92763cfc81d788f9de88f` | local paths are replaced by neutral ones and session ids by `<id>` |
| `results/audit-mdio.txt` | `7d315364401f8a73862a7b6dabeb51595194b21788ef8564ce353148ee2eea1d` | local paths are replaced by neutral ones |
| `results/audit-microwire.txt` | `fb632e4c250d9eec8828bc5f32685a70fec4f9103ba345ee46f248cc850993a0` | local paths are replaced by neutral ones |
| `results/audit-onewire_link.txt` | `f41c1635c6cc9d6cbb19125666ab8c66d706d1cab11417394f7b805cb9cb8606` | local paths are replaced by neutral ones |
| `results/audit-ook.txt` | `c0ac9c34f3ffd34a3284b402b427599a1ad5cac7ad6b7d88e698e5f6af9b1743` | local paths are replaced by neutral ones |
| `results/audit-reviewer.txt` | `7f7c88b7db4bd32794831bf47da8c7d7a62fe51220b517811d1d42408c585350` | local paths are replaced by neutral ones and session ids by `<id>` |
| `results/audit-sdcard_sd.txt` | `437e94a6626dca62239190ef2044ed6b5266e70e08bb24d7f7c72469abc600d1` | local paths are replaced by neutral ones |
| `results/audit-signature.txt` | `103e92c38bbdb6af487fa57d92fab01a51196c012844ffe6f1ab9f03ade310f3` | local paths are replaced by neutral ones |
| `results/audit-spdif.txt` | `c5642e5126b739fff2b905d9b8d7142e799262ef319edbbf6b7951c181287c46` | local paths are replaced by neutral ones |
| `results/audit-st7735.txt` | `55e6b25bc26d9e703b2fbdd780a6a52e09ffe6cfebbb08da6158ab7b9b7b56ec` | local paths are replaced by neutral ones |
| `results/audit-swd.txt` | `b2102d92e33b1bea16e7d743c9ee4b45b982470cee10f3df5fe8f794ab95374a` | local paths are replaced by neutral ones and session ids by `<id>` |
| `results/audit-usb_signalling.txt` | `bbb80e42272aa660231a5a174b702723cb5c9e35ebb61775f77b20c39c2a67a8` | local paths are replaced by neutral ones and session ids by `<id>` |
| `results/audit-xy2-100.txt` | `140aa646becffa4f7ca3781245d64342dee4c1116d142342521c635f07aeda34` | local paths are replaced by neutral ones |
| `results/audit-z80.txt` | `78851aa0da42e76003c3e383d919835aea98abb513a80a866453bf90da9c73cf` | local paths are replaced by neutral ones and session ids by `<id>` |
| `invented/results/audit-f02a.txt` | `11d801402369e433ce71a3856540943bbd317dc1cc5b4d18d9e7c7a7132209fd` | local paths are replaced by neutral ones and session ids by `<id>` |
| `invented/results/audit-f08b.txt` | `0f67a5af62f530347a21b9aa09b4ce10815d99ce7971aa7a67011727e2f591f4` | local paths are replaced by neutral ones and session ids by `<id>` |
| `invented/results/audit-f11b.txt` | `f9d501a45f0fd615abe5cba13ef4cae858a8acad02e2cd2404bd65238810e04a` | local paths are replaced by neutral ones and session ids by `<id>` |
| `invented/results/audit-f13a.txt` | `ce6ad61146a4a5e162555320c80d9b220994df9def2e1152cf0820d0d5bad633` | local paths are replaced by neutral ones |
| `invented/results/audit-f15a.txt` | `d2fad0b7ca69958f1a9a1605d8a4385c163fc787a574a5deb7d980d2f07b855f` | local paths are replaced by neutral ones and session ids by `<id>` |
| `invented/results/audit-f17a.txt` | `e0b164bf35c41fd03778f59558245fb1285dc1b1f09ebda25c007fe6774c103e` | local paths are replaced by neutral ones |
| `invented/results/audit-reviewer.txt` | `8162e6e59e8c1b56fc2071ecf0002bb20a56639b152322c346a5ae3110d8bddf` | local paths are replaced by neutral ones and session ids by `<id>` |

## Files that were in no hash list

| File | Original SHA-256 | What changed |
|---|---|---|
| `results/sigrok/lfast.txt` | `fd87b1dea5b791f8c29cb85fd61266d34b0549b34e645d8352abf44d46f9ddad` | local paths are replaced by neutral ones |
| `damage-review/lib.py` | `cebac55549710a6768911d0dc3f6526f1f3929d8e5ed4aef542a8014d7334ad4` | local paths are replaced by neutral ones |
| `damage-review/report_final.txt` | `3623234c87ade76968abded22cdf32cd34132d690e9e6714e268d6132590474e` | local paths are replaced by neutral ones |
| `results/pncheck-next/ac97.txt` | `85b1759fe75dd99295a7343bf57605bc89bdbd3cc43dab8ff76bbec2b6916988` | local paths are replaced by neutral ones |
| `results/pncheck-next/am230x.txt` | `f3a9040d70297913e9e4b5e22a9c386b6a4bbbaf6ef5cf3269bab500bea32755` | local paths are replaced by neutral ones |
| `results/pncheck-next/aud.txt` | `6b3b88c30ed1208408399af760b8ecb5ad2b28039a24718849e1cdfbd821abda` | local paths are replaced by neutral ones |
| `results/pncheck-next/avr_pdi.txt` | `3943577e02da7db6df857a59cfef17cf7b0b0af315c8843814ce05460c20f531` | local paths are replaced by neutral ones |
| `results/pncheck-next/caliper.txt` | `101fea5902c578884305a381406f506743025cf6d7e212e80602bcb983fbf470` | local paths are replaced by neutral ones |
| `results/pncheck-next/can.txt` | `43ae82063487b6ea9a884054e85f10256edfc897800f5ec12747499a2b195a55` | local paths are replaced by neutral ones |
| `results/pncheck-next/cec.txt` | `6f20f826a7c3aeb2198300bce28914502137c2eb9d28611389f9a29aa8fd1872` | local paths are replaced by neutral ones |
| `results/pncheck-next/cjtag.txt` | `4f83322320cf7d313ce344ece9da95bba7a48ef911294b319289e7484fda083e` | local paths are replaced by neutral ones |
| `results/pncheck-next/counter.txt` | `e06614155f08a9460ac9033e39d838a702dfdaca93ab8dd5f6feeb269e3b5281` | local paths are replaced by neutral ones |
| `results/pncheck-next/dali.txt` | `e36a33b129b9ebd8e6319f2fa2d596b5e60d7b3fdc1d07665b8400e7fc96761d` | local paths are replaced by neutral ones |
| `results/pncheck-next/dcf77.txt` | `b6a9e5d7d6025e0e8a6754d1df0239d5092b0ec913dfc351e8e9dce0c909189c` | local paths are replaced by neutral ones |
| `results/pncheck-next/dsi.txt` | `ee57d648d15e358ebf1b9b30d42ece93a93ca8f29b770fd45b8ef63af3c1f65a` | local paths are replaced by neutral ones |
| `results/pncheck-next/em4100.txt` | `69780db98ba4d2e37b8c5d74e5e6d7f46180be71671a4d5aead1a98b3c796f25` | local paths are replaced by neutral ones |
| `results/pncheck-next/em4305.txt` | `e65997ec837acd4d3e7a7c5e1c92a4a13a3b35ab4b2bfe23b0c00ea02ae521b4` | local paths are replaced by neutral ones |
| `results/pncheck-next/flexray.txt` | `778684946f0a38d73d7f0a2bd2afe1a6fc0ac2bcd5275e755177f07307226928` | local paths are replaced by neutral ones |
| `results/pncheck-next/graycode.txt` | `3ac955b70df03b99197a7ad6c434430254bcd58ef0de8507bd74176e6477bbc1` | local paths are replaced by neutral ones |
| `results/pncheck-next/guess_bitrate.txt` | `1e5b20ab9e503c1f58eb250ee70caa709ec2f4e5bfff58ff9177377ad12affa3` | local paths are replaced by neutral ones |
| `results/pncheck-next/i2c.txt` | `818fa63b1240ca39eba3627337e061c6c2d0bc80ecc2fb017698ebe364d4bc88` | local paths are replaced by neutral ones |
| `results/pncheck-next/i2s.txt` | `1590b8511c6dce423288dd2eedbc2ad7cf43f2624d1bf2c432d2ed817bb99f1e` | local paths are replaced by neutral ones |
| `results/pncheck-next/ieee488.txt` | `2743df0e7c3aebe014905224387b53593f3930c51f13e6a0815bbd3033e324dd` | local paths are replaced by neutral ones |
| `results/pncheck-next/ir_irmp.txt` | `11de7bd2549e263867c6e2c3a11847d19d8add76630fb8b090137efdf1f3479b` | local paths are replaced by neutral ones |
| `results/pncheck-next/ir_nec.txt` | `e7c47f11f19633329d28ec1d589ee5f93d64b72c40290dc595f5a4d3c2ebac30` | local paths are replaced by neutral ones |
| `results/pncheck-next/ir_rc5.txt` | `d0e0dc1613ddaf04297c373d123943360584cd1ab18b0ed44c336b557f5b92af` | local paths are replaced by neutral ones |
| `results/pncheck-next/ir_rc6.txt` | `a99024866843fa2f9bf59d53a8458326315203e3d4852e21566b536edd7f20bd` | local paths are replaced by neutral ones |
| `results/pncheck-next/ir_sirc.txt` | `8224d356ddac8d2fe2109e040d58c271afa1d40ff10ac74ea525dd7c1febfb69` | local paths are replaced by neutral ones |
| `results/pncheck-next/jitter.txt` | `632052b34a4c526c4732fb9e8efa166745d7fba62a4321079abdee37d6f1dcfb` | local paths are replaced by neutral ones |
| `results/pncheck-next/jtag.txt` | `cc7e0ba05f7325ec5a61b58ea0235a3315f9b38dad527c1f4af52a68e63d3090` | local paths are replaced by neutral ones |
| `results/pncheck-next/lfast.txt` | `abba29cee5f5f5722cd98a5c3c487d405bc0eb0969a90424cb75affc1100ad02` | local paths are replaced by neutral ones |
| `results/pncheck-next/lpc.txt` | `d230ffc66d60595128829173f2696ae8c02f6ea2c96f102540b2e607e002a206` | local paths are replaced by neutral ones |
| `results/pncheck-next/maple_bus.txt` | `1d27974c1e8902a681a23f63f435ad371ac7000e8e12e548f5d15a166441c903` | local paths are replaced by neutral ones |
| `results/pncheck-next/mcs48.txt` | `cfce745b4e700cad31c97f91fefb0eccb2ec9a0cbd6548aa44e76265676c1284` | local paths are replaced by neutral ones |
| `results/pncheck-next/mdio.txt` | `f7188c4c023f13d48eb2968c402aa00f1552417d9274d9257748d493c67ed334` | local paths are replaced by neutral ones |
| `results/pncheck-next/microwire.txt` | `535e90bd005092b4cd5ac25148f09b5813a80cf182cb82468f4181436996e960` | local paths are replaced by neutral ones |
| `results/pncheck-next/miller.txt` | `69b7ac8ae5ae24e78b425bb0d591fe1fc3c392635a7a4f85cd47bfc680d192f1` | local paths are replaced by neutral ones |
| `results/pncheck-next/morse.txt` | `d1921022974d0f022f8931cd8cd1218364b1616b2b1484bfabb8a2cc33924069` | local paths are replaced by neutral ones |
| `results/pncheck-next/numbers_and_state.txt` | `2d4e47a51cf12234bc0dc3efdb6f75bcf5413a1782d8eeb5147d3c5a299037f5` | local paths are replaced by neutral ones |
| `results/pncheck-next/onewire_link.txt` | `fa47c756ba1e0355ab92b8c816eeaeebf372c0ba2af86071bc0fc81a520a4da3` | local paths are replaced by neutral ones |
| `results/pncheck-next/ook.txt` | `c3190fc3533ac0b0110972a2a9e62ddcd54496e40ef2b72c63f784acca736622` | local paths are replaced by neutral ones |
| `results/pncheck-next/parallel.txt` | `2d8e68017f41e1cd2a640658b39c0fab633f9bc283bffecd10da7781555dcb5f` | local paths are replaced by neutral ones |
| `results/pncheck-next/pjdl.txt` | `a6d5452cee76486f522679707b615b15f5059a2673750067ee6c67d66957bcf0` | local paths are replaced by neutral ones |
| `results/pncheck-next/ps2.txt` | `fa870ea8950e8c57f3f586915be77acb21c5013d3bae2f3ad2e7b306a551cba1` | local paths are replaced by neutral ones |
| `results/pncheck-next/pwm.txt` | `e254b725edfc29f083d720ae1f1c1d482aadceffbfbbe984077a6eb8e73b9e48` | local paths are replaced by neutral ones |
| `results/pncheck-next/qi.txt` | `993bb99c0b1a63ab4417f5e3a462301657ca2a7f4f3a9e08e418f7693b304e59` | local paths are replaced by neutral ones |
| `results/pncheck-next/rc_encode.txt` | `b133d5b9d812601e900ed825a1135909c284359039a463e5cef0ab02e9d51366` | local paths are replaced by neutral ones |
| `results/pncheck-next/rgb_led_ws281x.txt` | `d53c9d91aef9c80d0077e063f599d387ce27e27d553e7f7a80bec68b7c207d3e` | local paths are replaced by neutral ones |
| `results/pncheck-next/sae_j1850_vpw.txt` | `4beceef79dfd569cd49e9e9d81c362c1a4a012043e967e1851dc10b1f66edeb6` | local paths are replaced by neutral ones |
| `results/pncheck-next/sda2506.txt` | `9c02bd87e90c67d4fe770773c8bd2ce3f2cbb6a23f06352bae316865663db0ae` | local paths are replaced by neutral ones |
| `results/pncheck-next/sdcard_sd.txt` | `e5a1908f08b0915213cea753eb909a9242106e5f6fb3fbb5e5563505c7d5d3a0` | local paths are replaced by neutral ones |
| `results/pncheck-next/sdq.txt` | `a723694df25746c737cc7571900d4bb49304bb3ca9aefe10d7d4b9ca9d5ad916` | local paths are replaced by neutral ones |
| `results/pncheck-next/seven_segment.txt` | `94f27dae4ab7cf5cc320c0a3037421cbd30a0a26c2d49e1b34f265d7519b1d4f` | local paths are replaced by neutral ones |
| `results/pncheck-next/signature.txt` | `7183a3ce7d8e6c59556287bec3e8a079a29651504576c0a3139d6d63c1a60559` | local paths are replaced by neutral ones |
| `results/pncheck-next/sle44xx.txt` | `32b86b6a641e32f223c0031a7156fea7d7ee3b716d8db3cc8333d3035eb838b5` | local paths are replaced by neutral ones |
| `results/pncheck-next/spdif.txt` | `7c25bab021580c57198db29e2a2b9b5b0dcfdc281ce9b86590f4978a8969145b` | local paths are replaced by neutral ones |
| `results/pncheck-next/spi.txt` | `dd2c85530c99a42147388b6c82c592a7d69baf6be406fc418267cbbddb19e428` | local paths are replaced by neutral ones |
| `results/pncheck-next/st7735.txt` | `b4ce912af17213eeec9dba7d19abad8a2054c2005d730e4e119e75140f7014bd` | local paths are replaced by neutral ones |
| `results/pncheck-next/stepper_motor.txt` | `bd88c10e4da8153c9a93c1c1784d801111ea9f96d87a8de1cffcdd93bf499f11` | local paths are replaced by neutral ones |
| `results/pncheck-next/swd.txt` | `d75b54cd5a2d039efb67fad500c3303dbda52ab81a04c9550fa70990c547faa2` | local paths are replaced by neutral ones |
| `results/pncheck-next/swim.txt` | `6b4b5478388cc0e6a37fd06edaa3bc023a040b286cf86d6a310f293643106999` | local paths are replaced by neutral ones |
| `results/pncheck-next/t55xx.txt` | `0b4a6d1f560f201c56900ee3922bfa7c068bf6be16c0415db7feb42c1d0f382a` | local paths are replaced by neutral ones |
| `results/pncheck-next/tdm_audio.txt` | `535c507841822f90ec27c74db1e7baf72c47717d5b6b52b2182b3e5abed50e9a` | local paths are replaced by neutral ones |
| `results/pncheck-next/timing.txt` | `e36d80be949b4a169e693f44a3577683361f0acac43facf6c5082b58c6048cb0` | local paths are replaced by neutral ones |
| `results/pncheck-next/tlc5620.txt` | `990fe5a1b9a98aad690bf0a74e030e32db98548dc86de9ecc8d1642a30523a56` | local paths are replaced by neutral ones |
| `results/pncheck-next/uart.txt` | `b3e3fd19ac223c1ec78b78c342cbf20d6655f00bfbcfe8479f823f289a584fed` | local paths are replaced by neutral ones |
| `results/pncheck-next/usb_power_delivery.txt` | `910ea82cedeabbad3e3e945949bba9d03450b75d1fa3ba3d34fc043c426867b2` | local paths are replaced by neutral ones |
| `results/pncheck-next/usb_signalling.txt` | `5340e85258f7fe4d26d8654c93cd78098131dfe8a6c6c2d591fdc36d52a007b2` | local paths are replaced by neutral ones |
| `results/pncheck-next/wiegand.txt` | `0ee9ef6c146616dbc2c19cf717a94e5d120807e7aa3830d9b9a52c4dabc5c7fb` | local paths are replaced by neutral ones |
| `results/pncheck-next/xy2-100.txt` | `7526cdfed0a64e59416ab3a6fb86f5b9e899950ae8e77ab61ff220d75b5f6b3d` | local paths are replaced by neutral ones |
| `results/pncheck-next/z80.txt` | `f39bc99750f676f2d7b9cde3bd5eba8e8a830a93bd7135cb12ab3d8b722156d3` | local paths are replaced by neutral ones |
| `invented/results/pncheck-next/f05a.txt` | `8537ca5a3844ccbe114ad9fe575cfee538da0cd31d22c215556cc831a657d1ff` | local paths are replaced by neutral ones |
| `invented/results/pncheck-next/f08b.txt` | `ea4fdaaf6b91162ffe643750c6c9aa3fba9be67b4e98ed49d0b3ec28e7e1afd5` | local paths are replaced by neutral ones |
| `invented/results/pncheck-next/f11b.txt` | `de59622bdec2352feb7786974bd6ce6d8d8316bf72833c2ebe649de1b2efb482` | local paths are replaced by neutral ones |
| `invented/results/pncheck-next/f12b.txt` | `c5764d06fe30c44a4ab4b337b51249e40003ef85b9a4eb1658c7f16001ccce91` | local paths are replaced by neutral ones |
| `invented/results/pncheck-next/f13a.txt` | `99d520c57a7fa547f74671b21aea93bf6579b07d3bf2d7b1df68e1f9e1e022da` | local paths are replaced by neutral ones |
| `invented/results/pncheck-next/f14b.txt` | `1bd7a49553da76e8d764836b5007ff6f999af526ff23c77ec2ff03bf2717327f` | local paths are replaced by neutral ones |
| `invented/results/pncheck-next/f15a.txt` | `b09f4c9d4fda47edcf2c3976133d03e4ce488fcc2357588bf6ad34b50e2c120a` | local paths are replaced by neutral ones |
| `invented/results/pncheck-next/f16a.txt` | `25483f74f78d39e03a08a194a1b6b7247b333efb96efd5327514b8143340e3a9` | local paths are replaced by neutral ones |
| `invented/results/pncheck-next/f17a.txt` | `32c75b4507dff4de4f5a2d7ca3696e37f3834fd6b1f0d0e31f8e18bfc8909f41` | local paths are replaced by neutral ones |

`damage-review/` has the scripts and tables behind `DEVIATIONS.md`. Copies of files that are here anyway, and of sigrok's decoders, are left out.
