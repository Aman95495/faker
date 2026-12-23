# Execution ledger

Attempt 1 throughout. Dollar amounts are modeled from provider token observations. Cached and thinking counts are subsets where identified. Missing provider fields stay empty in requests.csv. No billing export was available. UTC date 2026-12-23.

| Run | Experiment | Start UTC | Duration s | Sessions / requests | Input / output | Estimate USD | Edits / tool events | Stop |
|---|---|---|---:|---:|---:|---:|---:|---|
| [51241620852](https://github.com/Aman95495/goose-benchmarks/actions/runs/51241620852) | auth | 03:52:17 | 22 | 1 / 1 | 2 / 1 | 0.000005250 | 0 / 0 | probe |
| [51241917778](https://github.com/Aman95495/goose-benchmarks/actions/runs/51241917778) | small-single | 03:54:15 | 857 | 9 / 78 | 956934 / 34163 | 0.450132150 | 4 / 69 | ready |
| [51244345149](https://github.com/Aman95495/goose-benchmarks/actions/runs/51244345149) | bug-single | 04:09:58 | 777 | 8 / 96 | 1872121 / 24182 | 0.530271825 | 1 / 88 | clarification |
| [51246516070](https://github.com/Aman95495/goose-benchmarks/actions/runs/51246516070) | feature-single | 04:23:48 | 1117 | 12 / 115 | 2057475 / 41827 | 0.630718350 | 9 / 104 | ready |
| [51249519889](https://github.com/Aman95495/goose-benchmarks/actions/runs/51249519889) | small-swarm | 04:43:28 | 642 | 2 / 52 | 1348196 / 62017 | 0.491733750 | 0 / 51 | budget |
| [51251286003](https://github.com/Aman95495/goose-benchmarks/actions/runs/51251286003) | bug-swarm | 04:55:11 | 1098 | 6 / 96 | 3411806 / 72243 | 0.854842650 | 11 / 91 | incomplete |
| [51254305041](https://github.com/Aman95495/goose-benchmarks/actions/runs/51254305041) | feature-swarm | 05:14:31 | 838 | 4 / 89 | 2392239 / 33297 | 0.585874125 | 7 / 86 | ready |
| [51256620499](https://github.com/Aman95495/goose-benchmarks/actions/runs/51256620499) | review-conflict | 05:29:15 | 387 | 4 / 22 | 193266 / 29164 | 0.198263175 | 0 / 18 | ready |
| [51257692047](https://github.com/Aman95495/goose-benchmarks/actions/runs/51257692047) | review-edit | 05:35:58 | 1106 | 8 / 75 | 1191961 / 102286 | 0.775982475 | 1 / 68 | budget |
| [51260733880](https://github.com/Aman95495/goose-benchmarks/actions/runs/51260733880) | review-live | 05:55:40 | 265 | 2 / 12 | 129353 / 23620 | 0.136416000 | 0 / 10 | failed |
| [51261905306](https://github.com/Aman95495/goose-benchmarks/actions/runs/51261905306) | review-live2 | 06:03:05 | 194 | 1 / 8 | 114509 / 16368 | 0.103635150 | 0 / 7 | ready |
| [51262959064](https://github.com/Aman95495/goose-benchmarks/actions/runs/51262959064) | review-live3 | 06:09:28 | 541 | 5 / 44 | 901513 / 22598 | 0.307676850 | 5 / 39 | ready |
| [51264666855](https://github.com/Aman95495/goose-benchmarks/actions/runs/51264666855) | small-swarm2 | 06:19:45 | 305 | 2 / 41 | 1286841 / 9556 | 0.263749650 | 3 / 39 | ready |
| [51265703945](https://github.com/Aman95495/goose-benchmarks/actions/runs/51265703945) | small-single2 | 06:25:59 | 879 | 9 / 78 | 1155333 / 34080 | 0.448193025 | 3 / 69 | ready |

Total 807 observations, 17,516,951 tokens, USD 5.777494425 estimated. Conservative rounded usage USD 5.777851. No campaign budget reset.

## Evidence bindings

| Experiment | Integration | Tested project or synthetic head | Candidate envelope SHA-256 | Events |
|---|---|---|---|---:|
| auth | 0881d89a | N/A | none | 1 |
| small-single | 3eab3b73832c717028e70a29f297dbfd0be3e56f | 3eab3b73832c717028e70a29f297dbfd0be3e56f | 20f08d0ddb4c517cc4ac2cb931fc3a436055206aa0638f8c161078552fbb5b4a | 205 |
| bug-single | 3eab3b73832c717028e70a29f297dbfd0be3e56f | 6b201f13423097be826e2951492eaf7bfaf400fb | none | 229 |
| feature-single | 3eab3b73832c717028e70a29f297dbfd0be3e56f | 5c68d6273c857a1d1d37abddc90a93871b415c60 | 7088ce4e35099121f7d68aea849c5015ba8112ce9008f04600c9810dc67a0a15 | 301 |
| small-swarm | 3eab3b73832c717028e70a29f297dbfd0be3e56f | 3eab3b73832c717028e70a29f297dbfd0be3e56f | none | 117 |
| bug-swarm | 3eab3b73832c717028e70a29f297dbfd0be3e56f | d0767d069ef0cc0bdff90a87c6fdc9767c87ee6c | none | 245 |
| feature-swarm | 3eab3b73832c717028e70a29f297dbfd0be3e56f | cc1d0d9695383e5559814f94e9b60d580624aa82 | e1781e3159067d6697b7f155c23ec400c1f55f2c8d618469d5e003070f6ef9be | 211 |
| review-conflict | 3eab3b73832c717028e70a29f297dbfd0be3e56f | a773f47922222f35878e4ea4476bcdc748ad4f69 | d30678941ae12ca621ff07cd351e65da6433e80bb25cb93126cd3c51e9cc4186 | 65 |
| review-edit | 3eab3b73832c717028e70a29f297dbfd0be3e56f | 199aa33439491f6dd439a98c0f211d8e9cb789de | none | 196 |
| review-live | 3eab3b73832c717028e70a29f297dbfd0be3e56f | 2474fa68cfb612f358f92858e989d1612a06b0e4 | none | 37 |
| review-live2 | 7bd8722b94dda454a2b40d09f08bfb18ab84e558 | 2474fa68cfb612f358f92858e989d1612a06b0e4 | 574675bd81a081cd1c5f47f423b12374ce61a9125d7ca781d53236ac465a3ab5 | 24 |
| review-live3 | 2d9ed12299932de0eb3a506c1d2548f1d9811e48 | 2474fa68cfb612f358f92858e989d1612a06b0e4 | 310ba9b454db7917849532d2ada9285fc68f3b32239cc7ad629d0813e667f0e3 | 121 |
| small-swarm2 | 2d9ed12299932de0eb3a506c1d2548f1d9811e48 | 0dd82623a067dd1a27c9c1b435925a4b890c130c | c36fb4abe3853137e7b8874e283640fc53fde09e5054be411d4c2f2043424e0f | 103 |
| small-single2 | 2d9ed12299932de0eb3a506c1d2548f1d9811e48 | 6318ed4eed330762717ff6f879ba21c9424178cc | 748025db07fa6c8c0896f5f776d7d8cc339535917bb75d860f640786dd36a624 | 204 |
