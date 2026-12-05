# C++ and Go comparison

## 60-second summary

Fresh matched full matrix: 288 measured trials, seeds [7, 42, 2026], 3 repeat(s) each. 158472/158472 messages completed; 0 producer drops and 0 unknown outcomes.

Priority vs FIFO under push: cpp burst: 10.01% reduction (direction held; published magnitude inconclusive); cpp slow: 12.08% reduction (direction held; published magnitude inconclusive); go burst: 9.32% reduction (direction held; published magnitude inconclusive); go slow: 12.25% reduction (direction held; published magnitude inconclusive).

Credit, bulk-cost and pre-send findings are assessed below; a nonsignificant difference alone cannot establish equivalence. Tail results and resource measurements are reported separately.

C++ and Go trials ran sequentially in matched order; other host activity and drift are not ruled out. Go-only GC snapshots add measurement overhead that was not separately quantified; C++ has no matching GC collection. Timings are observational on this host; ACK means simulated sink completion, not durability.

Binary SHA-256: C++ `5c134f202b93f7dd60cf6a51a7066add0b89591ade260563c7f2b7609cfac1d0`; Go `8a8ee7fd4cef771b702ea1ec172d82e5b36d0a8d4237408feb329f9acb50639a`.

Binary sizes: C++ 150464 bytes; Go 10564114 bytes. Sizes are for the verified executables.

## Execution environment

The runner image is caller-declared, not independently attested. CPU and memory limits below are the recorded shared cgroup values.

| Field | Recorded value |
|---|---|
| platform | Linux-6.18.33.2-microsoft-standard-WSL2-x86_64-with-glibc2.39 |
| cpu_model | Intel(R) Core(TM) i9-10885H CPU @ 2.40GHz |
| cpu_count | 16 |
| python | 3.12.3 (main, Nov 25 2026, 18:13:16) [GCC 13.3.0] |
| cgroup_cpu_max | 400000 100000 |
| cgroup_memory_max | 1073741824 |
| gomemlimit | 921MiB |
| gomaxprocs | unavailable |
| gogc | unavailable |
| runner_image | sha256:3df4285355674a8698c56990704d59df5af895f68654e189f0d312e4235c8e75 |
| resource_method | tiny_launcher_wait4_v1 |
| resource_launcher_sha256 | 59da5e6cb30adb095bc9d9a33b42cf0d1f846d993336901ecd5101751c30868d |

## Completion and latency

Latency summaries use completed messages only; numbers are equal-seed averages of per-run statistics with conditional 95% bootstrap intervals in brackets. P99 is reported only if each included run has at least 1,000 completed messages. Run-level outcomes and raw ledgers remain linked in the evidence table.

| Implementation | Scenario | Mode | Class | Completed / generated | Drops | Unknown | Mean ms [95% CI] | Median ms [95% CI] | P90 ms [95% CI] | P99 ms [95% CI] |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---|
| cpp | steady | push/fifo | critical | 240 / 240 | 0 | 0 | 1.31 [1.23, 1.38] | 1.32 [1.19, 1.46] | 1.99 [1.85, 2.11] | unavailable |
| cpp | steady | push/fifo | bulk | 4260 / 4260 | 0 | 0 | 9.57 [9.51, 9.62] | 9.54 [9.46, 9.61] | 10.61 [10.55, 10.67] | unavailable |
| cpp | steady | push/priority | critical | 240 / 240 | 0 | 0 | 1.31 [1.23, 1.38] | 1.26 [1.12, 1.38] | 2.08 [1.98, 2.20] | unavailable |
| cpp | steady | push/priority | bulk | 4260 / 4260 | 0 | 0 | 9.50 [9.40, 9.58] | 9.43 [9.26, 9.56] | 10.58 [10.47, 10.69] | unavailable |
| cpp | steady | credit/fifo | critical | 240 / 240 | 0 | 0 | 1.50 [1.41, 1.59] | 1.42 [1.25, 1.59] | 2.40 [2.29, 2.54] | unavailable |
| cpp | steady | credit/fifo | bulk | 4260 / 4260 | 0 | 0 | 9.79 [9.65, 9.93] | 9.71 [9.48, 9.93] | 11.05 [10.95, 11.16] | unavailable |
| cpp | steady | credit/priority | critical | 240 / 240 | 0 | 0 | 1.42 [1.34, 1.50] | 1.27 [1.12, 1.38] | 2.45 [2.30, 2.59] | unavailable |
| cpp | steady | credit/priority | bulk | 4260 / 4260 | 0 | 0 | 9.67 [9.58, 9.76] | 9.52 [9.38, 9.65] | 10.96 [10.86, 11.07] | unavailable |
| cpp | burst | push/fifo | critical | 342 / 342 | 0 | 0 | 883.79 [862.63, 904.24] | 1089.08 [1068.77, 1108.27] | 1507.89 [1476.41, 1543.21] | unavailable |
| cpp | burst | push/fifo | bulk | 5967 / 5967 | 0 | 0 | 844.62 [825.35, 863.96] | 1025.32 [1002.13, 1047.14] | 1508.87 [1477.01, 1544.54] | unavailable |
| cpp | burst | push/priority | critical | 342 / 342 | 0 | 0 | 795.28 [774.37, 817.02] | 955.81 [929.31, 983.56] | 1445.01 [1407.67, 1482.81] | unavailable |
| cpp | burst | push/priority | bulk | 5967 / 5967 | 0 | 0 | 852.34 [830.66, 874.53] | 1004.58 [978.09, 1033.58] | 1577.53 [1535.39, 1620.68] | unavailable |
| cpp | burst | credit/fifo | critical | 342 / 342 | 0 | 0 | 909.80 [901.25, 918.16] | 1111.09 [1095.57, 1124.83] | 1558.84 [1542.06, 1573.82] | unavailable |
| cpp | burst | credit/fifo | bulk | 5967 / 5967 | 0 | 0 | 870.51 [862.38, 878.11] | 1056.64 [1037.48, 1074.03] | 1560.59 [1545.77, 1573.37] | unavailable |
| cpp | burst | credit/priority | critical | 342 / 342 | 0 | 0 | 800.86 [785.23, 815.36] | 969.56 [948.25, 989.41] | 1460.45 [1439.62, 1480.86] | unavailable |
| cpp | burst | credit/priority | bulk | 5967 / 5967 | 0 | 0 | 858.50 [843.89, 871.89] | 1023.02 [999.29, 1048.03] | 1587.41 [1561.76, 1609.20] | unavailable |
| cpp | slow | push/fifo | critical | 240 / 240 | 0 | 0 | 853.83 [832.94, 876.75] | 1017.11 [978.89, 1057.14] | 1236.19 [1225.33, 1248.80] | unavailable |
| cpp | slow | push/fifo | bulk | 4260 / 4260 | 0 | 0 | 781.12 [762.83, 801.66] | 998.64 [961.83, 1040.43] | 1253.56 [1243.42, 1264.50] | unavailable |
| cpp | slow | push/priority | critical | 240 / 240 | 0 | 0 | 750.69 [735.51, 766.77] | 922.04 [900.15, 946.00] | 1161.76 [1141.77, 1179.50] | unavailable |
| cpp | slow | push/priority | bulk | 4260 / 4260 | 0 | 0 | 784.42 [767.94, 800.69] | 1010.19 [980.34, 1040.03] | 1289.03 [1274.69, 1303.37] | unavailable |
| cpp | slow | credit/fifo | critical | 240 / 240 | 0 | 0 | 864.74 [840.97, 887.58] | 1048.47 [1010.18, 1083.06] | 1246.53 [1229.23, 1265.44] | unavailable |
| cpp | slow | credit/fifo | bulk | 4260 / 4260 | 0 | 0 | 795.53 [772.57, 816.90] | 1022.50 [970.68, 1067.97] | 1263.42 [1249.61, 1278.62] | unavailable |
| cpp | slow | credit/priority | critical | 240 / 240 | 0 | 0 | 760.45 [739.46, 781.04] | 926.21 [887.04, 966.18] | 1169.56 [1158.54, 1180.61] | unavailable |
| cpp | slow | credit/priority | bulk | 4260 / 4260 | 0 | 0 | 789.12 [770.23, 807.93] | 1019.75 [985.83, 1052.92] | 1299.29 [1282.13, 1315.55] | unavailable |
| cpp | outage | push/fifo | critical | 240 / 240 | 0 | 0 | 1001.30 [986.60, 1017.62] | 1190.81 [1155.68, 1226.22] | 1407.18 [1395.95, 1418.20] | unavailable |
| cpp | outage | push/fifo | bulk | 4260 / 4260 | 0 | 0 | 923.24 [909.04, 937.50] | 1186.49 [1158.48, 1214.79] | 1437.37 [1425.47, 1449.60] | unavailable |
| cpp | outage | push/priority | critical | 240 / 240 | 0 | 0 | 933.87 [922.81, 944.17] | 1148.00 [1124.81, 1168.48] | 1329.72 [1320.79, 1337.84] | unavailable |
| cpp | outage | push/priority | bulk | 4260 / 4260 | 0 | 0 | 937.32 [927.19, 946.52] | 1220.56 [1197.95, 1242.13] | 1458.33 [1447.95, 1468.79] | unavailable |
| cpp | outage | credit/fifo | critical | 240 / 240 | 0 | 0 | 1002.50 [985.08, 1018.26] | 1195.70 [1170.03, 1217.68] | 1421.42 [1407.26, 1435.63] | unavailable |
| cpp | outage | credit/fifo | bulk | 4260 / 4260 | 0 | 0 | 918.00 [901.71, 932.29] | 1157.25 [1132.33, 1178.97] | 1443.76 [1434.79, 1453.54] | unavailable |
| cpp | outage | credit/priority | critical | 240 / 240 | 0 | 0 | 943.99 [936.32, 951.61] | 1165.10 [1152.25, 1178.78] | 1340.68 [1324.46, 1359.31] | unavailable |
| cpp | outage | credit/priority | bulk | 4260 / 4260 | 0 | 0 | 948.30 [942.01, 954.25] | 1237.05 [1226.89, 1247.27] | 1471.75 [1458.91, 1486.47] | unavailable |
| go | steady | push/fifo | critical | 240 / 240 | 0 | 0 | 3.13 [2.91, 3.38] | 2.55 [2.43, 2.68] | 5.43 [4.66, 6.28] | unavailable |
| go | steady | push/fifo | bulk | 4260 / 4260 | 0 | 0 | 11.28 [11.04, 11.52] | 10.61 [10.29, 10.96] | 14.06 [13.42, 14.72] | unavailable |
| go | steady | push/priority | critical | 240 / 240 | 0 | 0 | 3.22 [2.90, 3.49] | 2.77 [2.50, 3.02] | 5.49 [4.82, 6.13] | unavailable |
| go | steady | push/priority | bulk | 4260 / 4260 | 0 | 0 | 11.55 [11.23, 11.91] | 11.05 [10.65, 11.50] | 14.09 [13.39, 14.88] | unavailable |
| go | steady | credit/fifo | critical | 240 / 240 | 0 | 0 | 3.50 [3.15, 3.82] | 2.68 [2.57, 2.79] | 6.30 [5.12, 7.51] | unavailable |
| go | steady | credit/fifo | bulk | 4260 / 4260 | 0 | 0 | 11.95 [11.53, 12.40] | 11.19 [10.63, 11.85] | 15.36 [14.41, 16.25] | unavailable |
| go | steady | credit/priority | critical | 240 / 240 | 0 | 0 | 3.49 [3.28, 3.68] | 2.95 [2.82, 3.10] | 5.38 [4.83, 5.93] | unavailable |
| go | steady | credit/priority | bulk | 4260 / 4260 | 0 | 0 | 11.56 [11.32, 11.82] | 10.93 [10.69, 11.18] | 14.49 [13.53, 15.74] | unavailable |
| go | burst | push/fifo | critical | 342 / 342 | 0 | 0 | 877.02 [865.27, 889.64] | 1062.94 [1037.68, 1086.67] | 1505.64 [1487.53, 1526.70] | unavailable |
| go | burst | push/fifo | bulk | 5967 / 5967 | 0 | 0 | 842.43 [831.89, 854.16] | 1025.25 [1011.28, 1039.63] | 1504.34 [1487.31, 1523.82] | unavailable |
| go | burst | push/priority | critical | 342 / 342 | 0 | 0 | 795.25 [788.91, 800.79] | 952.17 [939.49, 962.46] | 1457.45 [1441.38, 1473.35] | unavailable |
| go | burst | push/priority | bulk | 5967 / 5967 | 0 | 0 | 853.22 [847.18, 858.36] | 1012.64 [1006.37, 1019.68] | 1571.48 [1556.99, 1585.45] | unavailable |
| go | burst | credit/fifo | critical | 342 / 342 | 0 | 0 | 877.36 [860.85, 896.21] | 1068.65 [1055.15, 1083.76] | 1514.73 [1484.66, 1547.02] | unavailable |
| go | burst | credit/fifo | bulk | 5967 / 5967 | 0 | 0 | 841.97 [826.66, 859.42] | 1019.29 [1005.93, 1034.71] | 1510.31 [1482.38, 1541.57] | unavailable |
| go | burst | credit/priority | critical | 342 / 342 | 0 | 0 | 800.60 [784.96, 817.68] | 960.37 [933.76, 986.90] | 1462.26 [1429.30, 1494.66] | unavailable |
| go | burst | credit/priority | bulk | 5967 / 5967 | 0 | 0 | 854.75 [839.73, 870.87] | 1016.92 [1000.75, 1032.15] | 1578.80 [1550.71, 1605.37] | unavailable |
| go | slow | push/fifo | critical | 240 / 240 | 0 | 0 | 886.46 [877.23, 895.64] | 1077.46 [1065.08, 1095.51] | 1257.26 [1244.00, 1269.75] | unavailable |
| go | slow | push/fifo | bulk | 4260 / 4260 | 0 | 0 | 813.78 [804.62, 822.72] | 1057.15 [1042.17, 1073.45] | 1279.74 [1268.73, 1290.45] | unavailable |
| go | slow | push/priority | critical | 240 / 240 | 0 | 0 | 777.86 [762.30, 791.45] | 965.00 [944.29, 982.56] | 1143.55 [1130.15, 1156.53] | unavailable |
| go | slow | push/priority | bulk | 4260 / 4260 | 0 | 0 | 808.72 [793.87, 821.28] | 1065.30 [1041.17, 1085.52] | 1288.99 [1272.66, 1304.19] | unavailable |
| go | slow | credit/fifo | critical | 240 / 240 | 0 | 0 | 875.42 [862.22, 889.62] | 1072.56 [1053.97, 1092.44] | 1262.26 [1247.95, 1277.38] | unavailable |
| go | slow | credit/fifo | bulk | 4260 / 4260 | 0 | 0 | 803.60 [790.72, 817.07] | 1034.82 [1014.71, 1055.79] | 1282.15 [1268.17, 1297.17] | unavailable |
| go | slow | credit/priority | critical | 240 / 240 | 0 | 0 | 761.05 [747.65, 776.02] | 912.66 [888.79, 938.59] | 1157.13 [1143.85, 1167.75] | unavailable |
| go | slow | credit/priority | bulk | 4260 / 4260 | 0 | 0 | 788.04 [774.54, 803.09] | 1023.56 [1000.14, 1048.71] | 1287.96 [1274.45, 1302.99] | unavailable |
| go | outage | push/fifo | critical | 240 / 240 | 0 | 0 | 1037.14 [1021.55, 1053.83] | 1235.90 [1206.64, 1269.14] | 1444.40 [1431.33, 1457.68] | unavailable |
| go | outage | push/fifo | bulk | 4260 / 4260 | 0 | 0 | 950.13 [935.17, 965.83] | 1219.58 [1188.13, 1253.12] | 1462.61 [1455.72, 1469.92] | unavailable |
| go | outage | push/priority | critical | 240 / 240 | 0 | 0 | 946.49 [937.07, 955.56] | 1149.84 [1131.48, 1169.73] | 1335.60 [1327.32, 1344.77] | unavailable |
| go | outage | push/priority | bulk | 4260 / 4260 | 0 | 0 | 947.30 [939.33, 954.53] | 1236.07 [1216.58, 1253.95] | 1470.98 [1464.55, 1478.06] | unavailable |
| go | outage | credit/fifo | critical | 240 / 240 | 0 | 0 | 1032.90 [1012.10, 1052.63] | 1237.83 [1206.67, 1267.15] | 1432.70 [1421.50, 1444.40] | unavailable |
| go | outage | credit/fifo | bulk | 4260 / 4260 | 0 | 0 | 943.03 [921.83, 963.07] | 1209.67 [1168.55, 1249.68] | 1453.99 [1441.03, 1467.73] | unavailable |
| go | outage | credit/priority | critical | 240 / 240 | 0 | 0 | 944.84 [934.46, 954.68] | 1152.25 [1138.58, 1165.13] | 1331.18 [1320.48, 1341.82] | unavailable |
| go | outage | credit/priority | bulk | 4260 / 4260 | 0 | 0 | 941.88 [932.35, 950.94] | 1228.49 [1208.68, 1248.29] | 1468.96 [1458.85, 1479.51] | unavailable |

## Paired language latency comparison

Each matched case compares C++ with Go on the same workload. Positive reduction favors Go. Paired completed messages are used for descriptive effects; intervals are suppressed when any outcome is incomplete.

| Scenario | Mode | Class | Go vs C++ reduction | 95% CI | Both / C++ only / Go only / neither completed |
|---|---|---|---:|---|---|
| steady | push/fifo | critical | -139.65% | [-165.03, -115.26]% | 240 / 0 / 0 / 0 |
| steady | push/fifo | bulk | -17.85% | [-20.84, -15.03]% | 4260 / 0 / 0 / 0 |
| steady | push/priority | critical | -145.71% | [-176.71, -116.24]% | 240 / 0 / 0 / 0 |
| steady | push/priority | bulk | -21.66% | [-25.60, -17.88]% | 4260 / 0 / 0 / 0 |
| steady | credit/fifo | critical | -133.52% | [-166.08, -100.56]% | 240 / 0 / 0 / 0 |
| steady | credit/fifo | bulk | -22.01% | [-28.02, -16.83]% | 4260 / 0 / 0 / 0 |
| steady | credit/priority | critical | -145.02% | [-168.23, -125.03]% | 240 / 0 / 0 / 0 |
| steady | credit/priority | bulk | -19.56% | [-22.64, -17.17]% | 4260 / 0 / 0 / 0 |
| burst | push/fifo | critical | 0.77% | [-2.02, 3.56]% | 342 / 0 / 0 / 0 |
| burst | push/fifo | bulk | 0.26% | [-2.38, 2.87]% | 5967 / 0 / 0 / 0 |
| burst | push/priority | critical | 0.00% | [-2.65, 2.73]% | 342 / 0 / 0 / 0 |
| burst | push/priority | bulk | -0.10% | [-2.61, 2.41]% | 5967 / 0 / 0 / 0 |
| burst | credit/fifo | critical | 3.57% | [1.55, 5.36]% | 342 / 0 / 0 / 0 |
| burst | credit/fifo | bulk | 3.28% | [1.36, 5.01]% | 5967 / 0 / 0 / 0 |
| burst | credit/priority | critical | 0.03% | [-1.84, 2.14]% | 342 / 0 / 0 / 0 |
| burst | credit/priority | bulk | 0.44% | [-1.13, 2.22]% | 5967 / 0 / 0 / 0 |
| slow | push/fifo | critical | -3.82% | [-7.22, -0.05]% | 240 / 0 / 0 / 0 |
| slow | push/fifo | bulk | -4.18% | [-7.58, -0.33]% | 4260 / 0 / 0 / 0 |
| slow | push/priority | critical | -3.62% | [-6.58, -0.91]% | 240 / 0 / 0 / 0 |
| slow | push/priority | bulk | -3.10% | [-6.08, -0.63]% | 4260 / 0 / 0 / 0 |
| slow | credit/fifo | critical | -1.24% | [-4.24, 1.95]% | 240 / 0 / 0 / 0 |
| slow | credit/fifo | bulk | -1.01% | [-4.07, 2.15]% | 4260 / 0 / 0 / 0 |
| slow | credit/priority | critical | -0.08% | [-2.87, 2.26]% | 240 / 0 / 0 / 0 |
| slow | credit/priority | bulk | 0.14% | [-2.47, 2.23]% | 4260 / 0 / 0 / 0 |
| outage | push/fifo | critical | -3.58% | [-5.26, -1.45]% | 240 / 0 / 0 / 0 |
| outage | push/fifo | bulk | -2.91% | [-4.67, -0.67]% | 4260 / 0 / 0 / 0 |
| outage | push/priority | critical | -1.35% | [-3.10, 0.17]% | 240 / 0 / 0 / 0 |
| outage | push/priority | bulk | -1.06% | [-2.52, 0.27]% | 4260 / 0 / 0 / 0 |
| outage | credit/fifo | critical | -3.03% | [-4.51, -1.39]% | 240 / 0 / 0 / 0 |
| outage | credit/fifo | bulk | -2.73% | [-4.27, -1.19]% | 4260 / 0 / 0 / 0 |
| outage | credit/priority | critical | -0.09% | [-1.17, 1.08]% | 240 / 0 / 0 / 0 |
| outage | credit/priority | bulk | 0.68% | [-0.26, 1.68]% | 4260 / 0 / 0 / 0 |

The benchmark did not inject corruption, so it does not measure checksum detection. The [shared network test](<../tests/test_network.py>) exercises rejection of a corrupt payload; the Go [collector](<../go/internal/collector/server_test.go>) and [sink](<../go/internal/sink/sink_test.go>) tests also cover corrupt frames. Test-source coverage alone does not establish that these checks passed in this measurement.


## Replication verdicts

For burst and slow priority effects, the directional verdict held means the 95% interval is entirely above zero; didn’t hold means entirely below zero; otherwise inconclusive. Historical reference reductions were 10.40% (burst) and 13.31% (slow); those published magnitudes are not declared replicated without a predefined equivalence margin. Any losses or unknown outcomes make a verdict inconclusive. Mode-effect bootstrap resamples each mode’s repeats independently within each fixed seed because mode runs were shuffled, while the adjacent C++/Go comparison resamples matched run pairs. Intervals are conditional on the tested seeds and are weak with only three seeds. One seed or one repeat cannot support an interval. Credit directions describe each policy within a single scenario; a positive reduction favors credit over push. The historical across-scenario claim of no consistent gain remains inconclusive: no across-scenario decision criterion or equivalence margin was predefined. Pre-send share uses priority push separately for burst and slow, matching the historical scope (98.7% and 98.1%, respectively). It is the ratio of equal-seed averages of per-run mean pre-send and total critical latency; the paired components of each run are resampled jointly within seed. The stacked chart instead pools critical-message latency. No equivalence margin was specified for the historical magnitudes, so their replication remains inconclusive.

Pair counts are both completed / reference only / candidate only / neither, for the stated class, matched by seed, repeat label and logical ID; repeat labels do not establish timing pairing across modes.

| Implementation | Finding | Effect (positive favors candidate) | 95% CI | Pair counts | Verdict |
|---|---|---:|---|---|---|
| cpp | burst: priority vs FIFO, critical | 10.01% | [6.62, 13.22]% | 342 / 0 / 0 / 0 | direction held; magnitude inconclusive |
| cpp | slow: priority vs FIFO, critical | 12.08% | [9.19, 15.18]% | 240 / 0 / 0 / 0 | direction held; magnitude inconclusive |
| cpp | steady: credit vs push, critical | fifo: -14.56% CI [-24.00, -5.09]%; priority: -8.67% CI [-18.08, 0.12]% | see effect | fifo: 240 / 0 / 0 / 0; priority: 240 / 0 / 0 / 0 | fifo: favors push; priority: inconclusive |
| cpp | burst: credit vs push, critical | fifo: -2.94% CI [-5.65, -0.33]%; priority: -0.70% CI [-3.89, 2.61]% | see effect | fifo: 342 / 0 / 0 / 0; priority: 342 / 0 / 0 / 0 | fifo: favors push; priority: inconclusive |
| cpp | slow: credit vs push, critical | fifo: -1.28% CI [-4.96, 2.62]%; priority: -1.30% CI [-4.78, 2.27]% | see effect | fifo: 240 / 0 / 0 / 0; priority: 240 / 0 / 0 / 0 | fifo: inconclusive; priority: inconclusive |
| cpp | outage: credit vs push, critical | fifo: -0.12% CI [-2.26, 2.22]%; priority: -1.08% CI [-2.50, 0.32]% | see effect | fifo: 240 / 0 / 0 / 0; priority: 240 / 0 / 0 / 0 | fifo: inconclusive; priority: inconclusive |
| cpp | burst: bulk cost about 1% | -0.91% reduction | [-4.56, 2.56]% | 5967 / 0 / 0 / 0 | inconclusive |
| cpp | burst: priority push critical pre-send share (historical 98.7%) | 98.72% | [98.69, 98.75]% | 342 completed critical messages / 9 runs | magnitude inconclusive |
| cpp | slow: priority push critical pre-send share (historical 98.1%) | 98.27% | [98.09, 98.46]% | 240 completed critical messages / 9 runs | magnitude inconclusive |
| go | burst: priority vs FIFO, critical | 9.32% | [7.88, 10.79]% | 342 / 0 / 0 / 0 | direction held; magnitude inconclusive |
| go | slow: priority vs FIFO, critical | 12.25% | [10.39, 14.28]% | 240 / 0 / 0 / 0 | direction held; magnitude inconclusive |
| go | steady: credit vs push, critical | fifo: -11.63% CI [-25.93, 2.40]%; priority: -8.36% CI [-21.56, 2.74]% | see effect | fifo: 240 / 0 / 0 / 0; priority: 240 / 0 / 0 / 0 | fifo: inconclusive; priority: inconclusive |
| go | burst: credit vs push, critical | fifo: -0.04% CI [-2.66, 2.37]%; priority: -0.67% CI [-2.78, 1.44]% | see effect | fifo: 342 / 0 / 0 / 0; priority: 342 / 0 / 0 / 0 | fifo: inconclusive; priority: inconclusive |
| go | slow: credit vs push, critical | fifo: 1.25% CI [-0.62, 3.06]%; priority: 2.16% CI [-0.47, 4.73]% | see effect | fifo: 240 / 0 / 0 / 0; priority: 240 / 0 / 0 / 0 | fifo: inconclusive; priority: inconclusive |
| go | outage: credit vs push, critical | fifo: 0.41% CI [-2.04, 3.06]%; priority: 0.17% CI [-1.27, 1.63]% | see effect | fifo: 240 / 0 / 0 / 0; priority: 240 / 0 / 0 / 0 | fifo: inconclusive; priority: inconclusive |
| go | burst: bulk cost about 1% | -1.28% reduction | [-2.73, 0.27]% | 5967 / 0 / 0 / 0 | inconclusive |
| go | burst: priority push critical pre-send share (historical 98.7%) | 98.36% | [98.33, 98.39]% | 342 completed critical messages / 9 runs | magnitude inconclusive |
| go | slow: priority push critical pre-send share (historical 98.1%) | 97.85% | [97.70, 97.95]% | 240 completed critical messages / 9 runs | magnitude inconclusive |

## Resources

CPU is the sum of process-lifetime Linux wait4 user+system CPU for all three roles, normalized by completed messages; each RSS column is the mean of that role’s process peak, not a simultaneous combined peak. Resource columns are descriptive by implementation; paired CPU effects and confidence intervals were not calculated. wait4 includes the pre-exec launcher footprint, so peaks are not application-only; a Python parent can impose a particularly large RSS floor. Values are unavailable unless wait4 collection succeeded in every run. Go GC totals use runtime.MemStats pause deltas from per-role sidecars; histogram event counts use runtime/metrics and are not substituted for elapsed pause time.

| Implementation | Scenario | Mode | CPU s / 1,000 completed | Producer peak KiB | Collector peak KiB | Sink peak KiB | Go GC pause ms, producer / collector / sink | Go GC pause events, producer / collector / sink |
|---|---|---|---:|---:|---:|---:|---|---|
| cpp | steady | push/fifo | 1.50 | 4923.11 | 4454.67 | 4232.00 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | steady | push/priority | 1.42 | 4959.11 | 4469.78 | 4307.56 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | steady | credit/fifo | 1.61 | 4888.89 | 4505.78 | 4223.11 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | steady | credit/priority | 1.55 | 4879.11 | 4432.89 | 4304.00 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | burst | push/fifo | 2.69 | 5029.33 | 4510.22 | 4222.22 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | burst | push/priority | 2.69 | 4998.22 | 4499.56 | 4243.11 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | burst | credit/fifo | 3.00 | 4981.33 | 4632.44 | 4213.78 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | burst | credit/priority | 2.90 | 4828.89 | 4629.78 | 4209.33 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | slow | push/fifo | 2.67 | 4909.33 | 4600.89 | 4284.00 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | slow | push/priority | 2.80 | 4852.89 | 4609.33 | 4271.56 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | slow | credit/fifo | 2.97 | 4858.22 | 4578.22 | 4225.78 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | slow | credit/priority | 2.79 | 4910.67 | 4547.11 | 4293.78 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | outage | push/fifo | 2.82 | 4912.44 | 4565.33 | 4256.44 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | outage | push/priority | 2.76 | 4941.78 | 4566.67 | 4279.11 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | outage | credit/fifo | 2.76 | 4856.44 | 4599.11 | 4278.67 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| cpp | outage | credit/priority | 3.22 | 4868.44 | 4529.78 | 4252.89 | unavailable / unavailable / unavailable | unavailable / unavailable / unavailable |
| go | steady | push/fifo | 2.75 | 12701.33 | 12852.44 | 12167.11 | 0.960 (n=9) / 0.537 (n=9) / 0.641 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | steady | push/priority | 2.94 | 12624.44 | 12632.44 | 12196.44 | 1.066 (n=9) / 0.746 (n=9) / 0.681 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | steady | credit/fifo | 3.23 | 12654.67 | 12690.22 | 12202.22 | 1.274 (n=9) / 0.802 (n=9) / 0.791 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | steady | credit/priority | 3.19 | 12690.22 | 12652.44 | 12193.78 | 0.930 (n=9) / 0.719 (n=9) / 0.671 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | burst | push/fifo | 2.51 | 12683.56 | 12836.00 | 12218.22 | 0.830 (n=9) / 1.630 (n=9) / 0.699 (n=9) | 12.0 (n=9) / 12.0 (n=9) / 10.0 (n=9) |
| go | burst | push/priority | 2.57 | 12705.78 | 12740.00 | 12097.78 | 0.633 (n=9) / 1.981 (n=9) / 0.587 (n=9) | 12.0 (n=9) / 12.0 (n=9) / 10.0 (n=9) |
| go | burst | credit/fifo | 2.77 | 12840.00 | 12798.67 | 12262.67 | 0.946 (n=9) / 1.890 (n=9) / 0.616 (n=9) | 12.0 (n=9) / 12.0 (n=9) / 10.0 (n=9) |
| go | burst | credit/priority | 2.78 | 12760.89 | 12759.11 | 12133.33 | 0.806 (n=9) / 2.073 (n=9) / 0.613 (n=9) | 12.0 (n=9) / 12.0 (n=9) / 10.0 (n=9) |
| go | slow | push/fifo | 3.12 | 12724.00 | 12796.00 | 12146.67 | 0.460 (n=9) / 1.535 (n=9) / 0.707 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | slow | push/priority | 3.04 | 12626.67 | 12684.89 | 12224.89 | 0.483 (n=9) / 1.217 (n=9) / 0.681 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | slow | credit/fifo | 3.01 | 12615.11 | 12666.67 | 12234.67 | 0.584 (n=9) / 1.142 (n=9) / 0.592 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | slow | credit/priority | 3.01 | 12748.89 | 12694.67 | 12156.44 | 0.473 (n=9) / 0.968 (n=9) / 0.634 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | outage | push/fifo | 3.06 | 12676.89 | 12822.67 | 12220.89 | 0.585 (n=9) / 1.538 (n=9) / 0.826 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | outage | push/priority | 2.96 | 12712.00 | 12792.00 | 12013.78 | 0.565 (n=9) / 1.233 (n=9) / 0.508 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | outage | credit/fifo | 3.20 | 12836.00 | 12708.89 | 12221.78 | 0.632 (n=9) / 1.358 (n=9) / 0.571 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |
| go | outage | credit/priority | 3.09 | 12711.11 | 12780.89 | 12207.56 | 0.618 (n=9) / 1.380 (n=9) / 0.565 (n=9) | 8.0 (n=9) / 8.0 (n=9) / 8.0 (n=9) |

## Separate saturation sweep

This separate steady-load sweep compares 200 and 400 offered messages/s. The predeclared descriptive plateau criterion requires each of three equal bins in the final half, and the entire final half, to differ by at most 10% in both messages/s and decimal MB/s; the higher-rate run must also have known drops or post-offer completions of at least max(10, 1% generated). Unknown outcomes, unstable or unbounded cgroups, or a missing caller-declared image digest force an inconclusive result. One observation per rate does not establish a universal capacity or bottleneck.

The runner image digest is caller-declared rather than independently attested. Matching workload, role hashes, per-case artifacts, resource data, and recorded cgroup snapshots were independently validated.

| Implementation | Mode | Offered msg/s | Generated | Completed | Drops | Unknown | Completed after offer | Offer-window msg/s | Offer-window MB/s | Final-half msg/s | Final-half MB/s | Evidence |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| cpp | push/fifo | 200 | 6000 | 3599 | 2401 | 0 | 268 | 111.03 | 3.45 | 108.60 | 3.39 | [run metadata](<data/saturation-g7/cpp/200/steady-seed-42-push-fifo-1/run.json>) |
| cpp | push/fifo | 400 | 12000 | 3656 | 8344 | 0 | 271 | 112.83 | 3.52 | 111.47 | 3.48 | [run metadata](<data/saturation-g7/cpp/400/steady-seed-42-push-fifo-1/run.json>) |
| cpp | push/priority | 200 | 6000 | 3684 | 2316 | 0 | 265 | 113.97 | 3.54 | 111.87 | 3.48 | [run metadata](<data/saturation-g7/cpp/200/steady-seed-42-push-priority-1/run.json>) |
| cpp | push/priority | 400 | 12000 | 3640 | 8360 | 0 | 267 | 112.43 | 3.50 | 110.47 | 3.43 | [run metadata](<data/saturation-g7/cpp/400/steady-seed-42-push-priority-1/run.json>) |
| cpp | credit/fifo | 200 | 6000 | 3681 | 2319 | 0 | 266 | 113.83 | 3.55 | 110.73 | 3.46 | [run metadata](<data/saturation-g7/cpp/200/steady-seed-42-credit-fifo-1/run.json>) |
| cpp | credit/fifo | 400 | 12000 | 3647 | 8353 | 0 | 270 | 112.57 | 3.50 | 108.53 | 3.39 | [run metadata](<data/saturation-g7/cpp/400/steady-seed-42-credit-fifo-1/run.json>) |
| cpp | credit/priority | 200 | 6000 | 3627 | 2373 | 0 | 268 | 111.97 | 3.46 | 108.07 | 3.35 | [run metadata](<data/saturation-g7/cpp/200/steady-seed-42-credit-priority-1/run.json>) |
| cpp | credit/priority | 400 | 12000 | 3691 | 8309 | 0 | 270 | 114.03 | 3.54 | 114.67 | 3.54 | [run metadata](<data/saturation-g7/cpp/400/steady-seed-42-credit-priority-1/run.json>) |
| go | push/fifo | 200 | 6000 | 3839 | 2161 | 0 | 269 | 119.00 | 3.70 | 118.87 | 3.71 | [run metadata](<data/saturation-g7/go/200/steady-seed-42-push-fifo-1/run.json>) |
| go | push/fifo | 400 | 12000 | 3929 | 8071 | 0 | 269 | 122.00 | 3.80 | 122.87 | 3.80 | [run metadata](<data/saturation-g7/go/400/steady-seed-42-push-fifo-1/run.json>) |
| go | push/priority | 200 | 6000 | 3814 | 2186 | 0 | 267 | 118.23 | 3.69 | 116.73 | 3.66 | [run metadata](<data/saturation-g7/go/200/steady-seed-42-push-priority-1/run.json>) |
| go | push/priority | 400 | 12000 | 3920 | 8080 | 0 | 269 | 121.70 | 3.79 | 122.00 | 3.80 | [run metadata](<data/saturation-g7/go/400/steady-seed-42-push-priority-1/run.json>) |
| go | credit/fifo | 200 | 6000 | 3876 | 2124 | 0 | 267 | 120.30 | 3.73 | 121.93 | 3.77 | [run metadata](<data/saturation-g7/go/200/steady-seed-42-credit-fifo-1/run.json>) |
| go | credit/fifo | 400 | 12000 | 3908 | 8092 | 0 | 269 | 121.30 | 3.79 | 120.87 | 3.79 | [run metadata](<data/saturation-g7/go/400/steady-seed-42-credit-fifo-1/run.json>) |
| go | credit/priority | 200 | 6000 | 3909 | 2091 | 0 | 265 | 121.47 | 3.78 | 121.33 | 3.79 | [run metadata](<data/saturation-g7/go/200/steady-seed-42-credit-priority-1/run.json>) |
| go | credit/priority | 400 | 12000 | 3915 | 8085 | 0 | 270 | 121.50 | 3.79 | 121.53 | 3.79 | [run metadata](<data/saturation-g7/go/400/steady-seed-42-credit-priority-1/run.json>) |

| Implementation | Mode | Predeclared plateau assessment | Known backlog or drops / threshold |
|---|---|---|---:|
| cpp | push/fifo | observed_plateau_with_backlog | 8615 / 120 |
| cpp | push/priority | observed_plateau_with_backlog | 8627 / 120 |
| cpp | credit/fifo | observed_plateau_with_backlog | 8623 / 120 |
| cpp | credit/priority | inconclusive | 8579 / 120 |
| go | push/fifo | observed_plateau_with_backlog | 8340 / 120 |
| go | push/priority | observed_plateau_with_backlog | 8349 / 120 |
| go | credit/fifo | observed_plateau_with_backlog | 8361 / 120 |
| go | credit/priority | observed_plateau_with_backlog | 8355 / 120 |

![Saturation sweep messages per second](saturation-messages.svg)

![Saturation sweep MB per second](saturation-megabytes.svg)


## Tail extension

Each row is an individual extended tail run. Tail latency statistics use completed messages only; drops and unknown outcomes are excluded and shown separately. P99 requires at least 1,000 completed messages in that class. Confidence intervals are unavailable for these single runs.

| Implementation | Scenario | Mode | Seed | Repeat | Offered duration ms | Class | Generated | Completed n | Drops | Unknown | Mean ms | Median ms | P90 ms | P99 ms | Evidence |
|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| cpp | burst | push/fifo | 42 | 1 | 397830 | critical | 2770 | 1982 | 788 | 0 | 695.78 | 2.10 | 2515.38 | 2751.76 | [run metadata](<data/full-g7/tail/cpp/burst-seed-42-push-fifo-1/run.json>) |
| cpp | burst | push/fifo | 42 | 1 | 397830 | bulk | 52927 | 38557 | 14370 | 0 | 705.32 | 10.71 | 2536.68 | 2763.31 | [run metadata](<data/full-g7/tail/cpp/burst-seed-42-push-fifo-1/run.json>) |
| go | burst | push/fifo | 42 | 1 | 397830 | critical | 2770 | 2055 | 715 | 0 | 606.42 | 5.06 | 2223.00 | 2350.00 | [run metadata](<data/full-g7/tail/go/burst-seed-42-push-fifo-1/run.json>) |
| go | burst | push/fifo | 42 | 1 | 397830 | bulk | 52927 | 39620 | 13307 | 0 | 609.76 | 13.53 | 2247.84 | 2372.53 | [run metadata](<data/full-g7/tail/go/burst-seed-42-push-fifo-1/run.json>) |
| cpp | burst | push/priority | 42 | 1 | 397830 | critical | 2770 | 2004 | 766 | 0 | 639.94 | 2.07 | 2381.73 | 2611.96 | [run metadata](<data/full-g7/tail/cpp/burst-seed-42-push-priority-1/run.json>) |
| cpp | burst | push/priority | 42 | 1 | 397830 | bulk | 52927 | 38691 | 14236 | 0 | 676.22 | 10.64 | 2526.54 | 2760.29 | [run metadata](<data/full-g7/tail/cpp/burst-seed-42-push-priority-1/run.json>) |
| go | burst | push/priority | 42 | 1 | 397830 | critical | 2770 | 2034 | 736 | 0 | 559.61 | 4.64 | 2167.38 | 2253.76 | [run metadata](<data/full-g7/tail/go/burst-seed-42-push-priority-1/run.json>) |
| go | burst | push/priority | 42 | 1 | 397830 | bulk | 52927 | 39637 | 13290 | 0 | 606.30 | 13.57 | 2286.45 | 2382.15 | [run metadata](<data/full-g7/tail/go/burst-seed-42-push-priority-1/run.json>) |
| cpp | burst | credit/fifo | 42 | 1 | 397830 | critical | 2770 | 1961 | 809 | 0 | 620.68 | 2.76 | 2519.84 | 2708.84 | [run metadata](<data/full-g7/tail/cpp/burst-seed-42-credit-fifo-1/run.json>) |
| cpp | burst | credit/fifo | 42 | 1 | 397830 | bulk | 52927 | 38606 | 14321 | 0 | 657.66 | 11.21 | 2563.13 | 2735.04 | [run metadata](<data/full-g7/tail/cpp/burst-seed-42-credit-fifo-1/run.json>) |
| go | burst | credit/fifo | 42 | 1 | 397830 | critical | 2770 | 2041 | 729 | 0 | 578.09 | 5.14 | 2212.36 | 2322.11 | [run metadata](<data/full-g7/tail/go/burst-seed-42-credit-fifo-1/run.json>) |
| go | burst | credit/fifo | 42 | 1 | 397830 | bulk | 52927 | 39654 | 13273 | 0 | 592.73 | 13.71 | 2240.66 | 2342.31 | [run metadata](<data/full-g7/tail/go/burst-seed-42-credit-fifo-1/run.json>) |
| cpp | burst | credit/priority | 42 | 1 | 397830 | critical | 2770 | 1988 | 782 | 0 | 672.89 | 2.74 | 2411.72 | 2651.37 | [run metadata](<data/full-g7/tail/cpp/burst-seed-42-credit-priority-1/run.json>) |
| cpp | burst | credit/priority | 42 | 1 | 397830 | bulk | 52927 | 38588 | 14339 | 0 | 715.09 | 11.16 | 2559.60 | 2791.17 | [run metadata](<data/full-g7/tail/cpp/burst-seed-42-credit-priority-1/run.json>) |
| go | burst | credit/priority | 42 | 1 | 397830 | critical | 2770 | 2047 | 723 | 0 | 570.29 | 5.19 | 2160.31 | 2246.04 | [run metadata](<data/full-g7/tail/go/burst-seed-42-credit-priority-1/run.json>) |
| go | burst | credit/priority | 42 | 1 | 397830 | bulk | 52927 | 39680 | 13247 | 0 | 609.66 | 13.66 | 2281.41 | 2366.88 | [run metadata](<data/full-g7/tail/go/burst-seed-42-credit-priority-1/run.json>) |
| cpp | slow | push/fifo | 42 | 1 | 397830 | critical | 2000 | 1475 | 525 | 0 | 1331.05 | 2.08 | 1818.47 | 21160.03 | [run metadata](<data/full-g7/tail/cpp/slow-seed-42-push-fifo-1/run.json>) |
| cpp | slow | push/fifo | 42 | 1 | 397830 | bulk | 37783 | 28188 | 9595 | 0 | 1301.62 | 10.69 | 1820.44 | 21278.51 | [run metadata](<data/full-g7/tail/cpp/slow-seed-42-push-fifo-1/run.json>) |
| go | slow | push/fifo | 42 | 1 | 397830 | critical | 2000 | 1485 | 515 | 0 | 1397.69 | 4.36 | 1668.60 | 20626.22 | [run metadata](<data/full-g7/tail/go/slow-seed-42-push-fifo-1/run.json>) |
| go | slow | push/fifo | 42 | 1 | 397830 | bulk | 37783 | 28208 | 9575 | 0 | 1226.16 | 13.08 | 1630.11 | 20864.95 | [run metadata](<data/full-g7/tail/go/slow-seed-42-push-fifo-1/run.json>) |
| cpp | slow | push/priority | 42 | 1 | 397830 | critical | 2000 | 1469 | 531 | 0 | 1227.48 | 2.03 | 1897.64 | 20626.16 | [run metadata](<data/full-g7/tail/cpp/slow-seed-42-push-priority-1/run.json>) |
| cpp | slow | push/priority | 42 | 1 | 397830 | bulk | 37783 | 28178 | 9605 | 0 | 1340.70 | 10.61 | 2082.50 | 21873.58 | [run metadata](<data/full-g7/tail/cpp/slow-seed-42-push-priority-1/run.json>) |
| go | slow | push/priority | 42 | 1 | 397830 | critical | 2000 | 1467 | 533 | 0 | 1092.04 | 4.32 | 1237.02 | 20451.19 | [run metadata](<data/full-g7/tail/go/slow-seed-42-push-priority-1/run.json>) |
| go | slow | push/priority | 42 | 1 | 397830 | bulk | 37783 | 28202 | 9581 | 0 | 1233.85 | 13.11 | 1613.51 | 21652.53 | [run metadata](<data/full-g7/tail/go/slow-seed-42-push-priority-1/run.json>) |
| cpp | slow | credit/fifo | 42 | 1 | 397830 | critical | 2000 | 1467 | 533 | 0 | 1212.71 | 2.63 | 1554.07 | 21129.96 | [run metadata](<data/full-g7/tail/cpp/slow-seed-42-credit-fifo-1/run.json>) |
| cpp | slow | credit/fifo | 42 | 1 | 397830 | bulk | 37783 | 28185 | 9598 | 0 | 1269.15 | 11.12 | 1652.27 | 21217.62 | [run metadata](<data/full-g7/tail/cpp/slow-seed-42-credit-fifo-1/run.json>) |
| go | slow | credit/fifo | 42 | 1 | 397830 | critical | 2000 | 1461 | 539 | 0 | 1115.51 | 4.21 | 1377.72 | 20911.82 | [run metadata](<data/full-g7/tail/go/slow-seed-42-credit-fifo-1/run.json>) |
| go | slow | credit/fifo | 42 | 1 | 397830 | bulk | 37783 | 28211 | 9572 | 0 | 1226.70 | 13.21 | 1568.01 | 21050.90 | [run metadata](<data/full-g7/tail/go/slow-seed-42-credit-fifo-1/run.json>) |
| cpp | slow | credit/priority | 42 | 1 | 397830 | critical | 2000 | 1475 | 525 | 0 | 1280.30 | 2.65 | 1893.59 | 20740.38 | [run metadata](<data/full-g7/tail/cpp/slow-seed-42-credit-priority-1/run.json>) |
| cpp | slow | credit/priority | 42 | 1 | 397830 | bulk | 37783 | 28188 | 9595 | 0 | 1310.68 | 11.10 | 2018.23 | 21873.70 | [run metadata](<data/full-g7/tail/cpp/slow-seed-42-credit-priority-1/run.json>) |
| go | slow | credit/priority | 42 | 1 | 397830 | critical | 2000 | 1462 | 538 | 0 | 1080.05 | 4.21 | 1073.97 | 20501.73 | [run metadata](<data/full-g7/tail/go/slow-seed-42-credit-priority-1/run.json>) |
| go | slow | credit/priority | 42 | 1 | 397830 | bulk | 37783 | 28206 | 9577 | 0 | 1220.36 | 13.06 | 1448.98 | 21656.21 | [run metadata](<data/full-g7/tail/go/slow-seed-42-credit-priority-1/run.json>) |

## Separate event diagnostics

These are separate tracing-off/on trials, not baseline comparison samples. The event files use CLOCK_MONOTONIC in a validated common time namespace. Stage means are producer-local and use completed messages with an ordered, sign-resolved chain; intended-clock conversion uncertainty is recorded. Missing or uncertainty-crossing chains are excluded and counted. Tracing adds clock calls, buffering and locks.

Diagnostic workload: 5000 ms, 100.0 messages/s, critical fraction 0.05, queue 16, buffer 262144 bytes, sink 4194304.0 bytes/s; scenarios ['steady', 'burst', 'slow', 'outage'], seeds [42], repeats 1. The caller-declared runner image matches the baseline declaration; the declaration is not independently attested. Diagnostic C++ uses separately verified SHA-256 `83fa4d968ecaf7a93e0259d7cd63b2229b14ed9079e3e39a8049b6bbd70c67fa`, which differs from the original baseline binary. Events-off and events-on both use that diagnostic build; their difference does not measure the diagnostic build's disabled-check overhead relative to the original.

Overhead is the matched trace-on versus trace-off change in mean latency, for messages completed in both runs; a positive value means tracing was slower. These are individual paired observations, not confidence intervals. Outcome changes are reported for the whole trial.

| Implementation | Scenario | Mode | Seed | Repeat | Class | Stage n | Uncertain n | Max intended uncertainty ns | Lateness ms | Creation→enqueue ms | Queue ms | Preparation/connect ms | Trace overhead | Paired n | Outcome changes | Evidence |
|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| cpp | steady | push/fifo | 42 | 1 | critical | 22 | 0 | 1106 | 0.24 | 0.00 | 0.11 | 0.01 | 11.52% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/steady-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/steady-seed-42-push-fifo-1/run.json>) |
| cpp | steady | push/fifo | 42 | 1 | bulk | 478 | 0 | 503 | 0.20 | 0.00 | 0.08 | 0.06 | -1.19% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/steady-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/steady-seed-42-push-fifo-1/run.json>) |
| go | steady | push/fifo | 42 | 1 | critical | 22 | 0 | 7320 | 0.58 | 0.00 | 0.01 | 0.00 | -7.56% | 22 | 0 | [off](<data/diagnostic-g7/go/off/steady-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/steady-seed-42-push-fifo-1/run.json>) |
| go | steady | push/fifo | 42 | 1 | bulk | 478 | 0 | 364531 | 0.61 | 0.01 | 0.01 | 0.17 | 1.70% | 478 | 0 | [off](<data/diagnostic-g7/go/off/steady-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/steady-seed-42-push-fifo-1/run.json>) |
| cpp | steady | push/priority | 42 | 1 | critical | 22 | 0 | 396 | 0.17 | 0.00 | 0.14 | 0.01 | 0.06% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/steady-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/steady-seed-42-push-priority-1/run.json>) |
| cpp | steady | push/priority | 42 | 1 | bulk | 478 | 0 | 1187 | 0.19 | 0.00 | 0.13 | 0.10 | 0.53% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/steady-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/steady-seed-42-push-priority-1/run.json>) |
| go | steady | push/priority | 42 | 1 | critical | 22 | 0 | 32454 | 0.65 | 0.00 | 0.01 | 0.00 | 10.69% | 22 | 0 | [off](<data/diagnostic-g7/go/off/steady-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/steady-seed-42-push-priority-1/run.json>) |
| go | steady | push/priority | 42 | 1 | bulk | 478 | 0 | 174139 | 0.63 | 0.00 | 0.02 | 0.18 | 3.68% | 478 | 0 | [off](<data/diagnostic-g7/go/off/steady-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/steady-seed-42-push-priority-1/run.json>) |
| cpp | steady | credit/fifo | 42 | 1 | critical | 22 | 0 | 790 | 0.15 | 0.00 | 0.10 | 0.01 | -19.35% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/steady-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/steady-seed-42-credit-fifo-1/run.json>) |
| cpp | steady | credit/fifo | 42 | 1 | bulk | 478 | 0 | 1581 | 0.14 | 0.00 | 0.10 | 0.07 | -5.77% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/steady-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/steady-seed-42-credit-fifo-1/run.json>) |
| go | steady | credit/fifo | 42 | 1 | critical | 22 | 0 | 11962 | 0.61 | 0.00 | 0.01 | 0.00 | -10.75% | 22 | 0 | [off](<data/diagnostic-g7/go/off/steady-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/steady-seed-42-credit-fifo-1/run.json>) |
| go | steady | credit/fifo | 42 | 1 | bulk | 478 | 0 | 107747 | 0.65 | 0.00 | 0.01 | 0.19 | -1.90% | 478 | 0 | [off](<data/diagnostic-g7/go/off/steady-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/steady-seed-42-credit-fifo-1/run.json>) |
| cpp | steady | credit/priority | 42 | 1 | critical | 22 | 0 | 495 | 0.18 | 0.00 | 0.12 | 0.01 | 4.47% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/steady-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/steady-seed-42-credit-priority-1/run.json>) |
| cpp | steady | credit/priority | 42 | 1 | bulk | 478 | 0 | 1385 | 0.20 | 0.00 | 0.13 | 0.09 | 2.13% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/steady-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/steady-seed-42-credit-priority-1/run.json>) |
| go | steady | credit/priority | 42 | 1 | critical | 22 | 0 | 12625 | 0.61 | 0.01 | 0.01 | 0.00 | -14.59% | 22 | 0 | [off](<data/diagnostic-g7/go/off/steady-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/steady-seed-42-credit-priority-1/run.json>) |
| go | steady | credit/priority | 42 | 1 | bulk | 478 | 0 | 97315 | 0.64 | 0.00 | 0.01 | 0.17 | -2.22% | 478 | 0 | [off](<data/diagnostic-g7/go/off/steady-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/steady-seed-42-credit-priority-1/run.json>) |
| cpp | burst | push/fifo | 42 | 1 | critical | 34 | 0 | 597 | 0.18 | 0.00 | 841.72 | 0.01 | -6.36% | 34 | 0 | [off](<data/diagnostic-g7/cpp/off/burst-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/burst-seed-42-push-fifo-1/run.json>) |
| cpp | burst | push/fifo | 42 | 1 | bulk | 667 | 0 | 994 | 0.17 | 0.00 | 784.25 | 0.06 | -4.98% | 667 | 0 | [off](<data/diagnostic-g7/cpp/off/burst-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/burst-seed-42-push-fifo-1/run.json>) |
| go | burst | push/fifo | 42 | 1 | critical | 34 | 0 | 24160 | 0.62 | 0.00 | 846.30 | 0.01 | 0.01% | 34 | 0 | [off](<data/diagnostic-g7/go/off/burst-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/burst-seed-42-push-fifo-1/run.json>) |
| go | burst | push/fifo | 42 | 1 | bulk | 667 | 0 | 119515 | 0.66 | 0.00 | 775.18 | 0.20 | -0.13% | 667 | 0 | [off](<data/diagnostic-g7/go/off/burst-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/burst-seed-42-push-fifo-1/run.json>) |
| cpp | burst | push/priority | 42 | 1 | critical | 34 | 0 | 299 | 0.18 | 0.00 | 824.34 | 0.00 | -2.86% | 34 | 0 | [off](<data/diagnostic-g7/cpp/off/burst-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/burst-seed-42-push-priority-1/run.json>) |
| cpp | burst | push/priority | 42 | 1 | bulk | 667 | 0 | 15998 | 0.18 | 0.00 | 753.19 | 0.06 | -2.49% | 667 | 0 | [off](<data/diagnostic-g7/cpp/off/burst-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/burst-seed-42-push-priority-1/run.json>) |
| go | burst | push/priority | 42 | 1 | critical | 34 | 0 | 57868 | 0.61 | 0.01 | 757.78 | 0.00 | -4.54% | 34 | 0 | [off](<data/diagnostic-g7/go/off/burst-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/burst-seed-42-push-priority-1/run.json>) |
| go | burst | push/priority | 42 | 1 | bulk | 667 | 0 | 49192 | 0.62 | 0.00 | 698.08 | 0.12 | -3.16% | 667 | 0 | [off](<data/diagnostic-g7/go/off/burst-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/burst-seed-42-push-priority-1/run.json>) |
| cpp | burst | credit/fifo | 42 | 1 | critical | 34 | 0 | 1295 | 0.18 | 0.00 | 853.72 | 0.00 | 3.42% | 34 | 0 | [off](<data/diagnostic-g7/cpp/off/burst-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/burst-seed-42-credit-fifo-1/run.json>) |
| cpp | burst | credit/fifo | 42 | 1 | bulk | 667 | 0 | 2788 | 0.20 | 0.00 | 785.28 | 0.07 | 3.04% | 667 | 0 | [off](<data/diagnostic-g7/cpp/off/burst-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/burst-seed-42-credit-fifo-1/run.json>) |
| go | burst | credit/fifo | 42 | 1 | critical | 34 | 0 | 175987 | 0.62 | 0.00 | 817.34 | 0.01 | 2.59% | 34 | 0 | [off](<data/diagnostic-g7/go/off/burst-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/burst-seed-42-credit-fifo-1/run.json>) |
| go | burst | credit/fifo | 42 | 1 | bulk | 667 | 0 | 204660 | 0.66 | 0.00 | 752.90 | 0.16 | 2.55% | 667 | 0 | [off](<data/diagnostic-g7/go/off/burst-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/burst-seed-42-credit-fifo-1/run.json>) |
| cpp | burst | credit/priority | 42 | 1 | critical | 34 | 0 | 519 | 0.23 | 0.00 | 818.20 | 0.00 | 0.24% | 34 | 0 | [off](<data/diagnostic-g7/cpp/off/burst-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/burst-seed-42-credit-priority-1/run.json>) |
| cpp | burst | credit/priority | 42 | 1 | bulk | 667 | 0 | 1443 | 0.20 | 0.00 | 744.95 | 0.06 | 0.57% | 667 | 0 | [off](<data/diagnostic-g7/cpp/off/burst-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/burst-seed-42-credit-priority-1/run.json>) |
| go | burst | credit/priority | 42 | 1 | critical | 34 | 0 | 12732 | 0.64 | 0.00 | 815.71 | 0.01 | -5.21% | 34 | 0 | [off](<data/diagnostic-g7/go/off/burst-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/burst-seed-42-credit-priority-1/run.json>) |
| go | burst | credit/priority | 42 | 1 | bulk | 667 | 0 | 289819 | 0.63 | 0.00 | 743.75 | 0.15 | -4.17% | 667 | 0 | [off](<data/diagnostic-g7/go/off/burst-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/burst-seed-42-credit-priority-1/run.json>) |
| cpp | slow | push/fifo | 42 | 1 | critical | 22 | 0 | 297 | 0.11 | 0.00 | 683.81 | 0.00 | 4.47% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/slow-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/slow-seed-42-push-fifo-1/run.json>) |
| cpp | slow | push/fifo | 42 | 1 | bulk | 478 | 0 | 3062 | 0.19 | 0.00 | 690.40 | 0.08 | 4.71% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/slow-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/slow-seed-42-push-fifo-1/run.json>) |
| go | slow | push/fifo | 42 | 1 | critical | 22 | 0 | 31548 | 0.76 | 0.00 | 690.10 | 0.01 | 6.63% | 22 | 0 | [off](<data/diagnostic-g7/go/off/slow-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/slow-seed-42-push-fifo-1/run.json>) |
| go | slow | push/fifo | 42 | 1 | bulk | 478 | 0 | 139697 | 0.73 | 0.00 | 695.46 | 0.18 | 6.29% | 478 | 0 | [off](<data/diagnostic-g7/go/off/slow-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/slow-seed-42-push-fifo-1/run.json>) |
| cpp | slow | push/priority | 42 | 1 | critical | 22 | 0 | 593 | 0.18 | 0.00 | 736.01 | 0.00 | 2.89% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/slow-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/slow-seed-42-push-priority-1/run.json>) |
| cpp | slow | push/priority | 42 | 1 | bulk | 478 | 0 | 3156 | 0.20 | 0.00 | 721.02 | 0.09 | 2.43% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/slow-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/slow-seed-42-push-priority-1/run.json>) |
| go | slow | push/priority | 42 | 1 | critical | 22 | 0 | 30174 | 0.79 | 0.00 | 736.42 | 0.02 | 6.08% | 22 | 0 | [off](<data/diagnostic-g7/go/off/slow-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/slow-seed-42-push-priority-1/run.json>) |
| go | slow | push/priority | 42 | 1 | bulk | 478 | 0 | 84257 | 0.72 | 0.00 | 724.52 | 0.24 | 5.46% | 478 | 0 | [off](<data/diagnostic-g7/go/off/slow-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/slow-seed-42-push-priority-1/run.json>) |
| cpp | slow | credit/fifo | 42 | 1 | critical | 22 | 0 | 691 | 0.15 | 0.00 | 689.02 | 0.00 | -0.68% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/slow-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/slow-seed-42-credit-fifo-1/run.json>) |
| cpp | slow | credit/fifo | 42 | 1 | bulk | 478 | 0 | 3548 | 0.16 | 0.00 | 699.85 | 0.08 | 0.55% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/slow-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/slow-seed-42-credit-fifo-1/run.json>) |
| go | slow | credit/fifo | 42 | 1 | critical | 22 | 0 | 17362 | 0.75 | 0.00 | 664.52 | 0.01 | 0.19% | 22 | 0 | [off](<data/diagnostic-g7/go/off/slow-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/slow-seed-42-credit-fifo-1/run.json>) |
| go | slow | credit/fifo | 42 | 1 | bulk | 478 | 0 | 151023 | 0.75 | 0.01 | 666.01 | 0.21 | 0.35% | 478 | 0 | [off](<data/diagnostic-g7/go/off/slow-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/slow-seed-42-credit-fifo-1/run.json>) |
| cpp | slow | credit/priority | 42 | 1 | critical | 22 | 0 | 494 | 0.20 | 0.00 | 682.26 | 0.00 | 3.30% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/slow-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/slow-seed-42-credit-priority-1/run.json>) |
| cpp | slow | credit/priority | 42 | 1 | bulk | 478 | 0 | 2761 | 0.21 | 0.00 | 673.44 | 0.07 | 2.92% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/slow-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/slow-seed-42-credit-priority-1/run.json>) |
| go | slow | credit/priority | 42 | 1 | critical | 22 | 0 | 8183 | 0.76 | 0.00 | 677.53 | 0.01 | 1.16% | 22 | 0 | [off](<data/diagnostic-g7/go/off/slow-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/slow-seed-42-credit-priority-1/run.json>) |
| go | slow | credit/priority | 42 | 1 | bulk | 478 | 0 | 213416 | 0.69 | 0.00 | 666.27 | 0.19 | 1.01% | 478 | 0 | [off](<data/diagnostic-g7/go/off/slow-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/slow-seed-42-credit-priority-1/run.json>) |
| cpp | outage | push/fifo | 42 | 1 | critical | 22 | 0 | 396 | 0.11 | 0.00 | 704.11 | 0.00 | -6.85% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/outage-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/outage-seed-42-push-fifo-1/run.json>) |
| cpp | outage | push/fifo | 42 | 1 | bulk | 478 | 0 | 2466 | 0.11 | 0.00 | 734.31 | 0.06 | -5.64% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/outage-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/outage-seed-42-push-fifo-1/run.json>) |
| go | outage | push/fifo | 42 | 1 | critical | 22 | 0 | 9563 | 0.59 | 0.00 | 751.70 | 0.00 | 5.51% | 22 | 0 | [off](<data/diagnostic-g7/go/off/outage-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/outage-seed-42-push-fifo-1/run.json>) |
| go | outage | push/fifo | 42 | 1 | bulk | 478 | 0 | 40317 | 0.62 | 0.00 | 781.79 | 0.13 | 4.50% | 478 | 0 | [off](<data/diagnostic-g7/go/off/outage-seed-42-push-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/outage-seed-42-push-fifo-1/run.json>) |
| cpp | outage | push/priority | 42 | 1 | critical | 22 | 0 | 395 | 0.14 | 0.00 | 774.48 | 0.00 | 3.38% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/outage-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/outage-seed-42-push-priority-1/run.json>) |
| cpp | outage | push/priority | 42 | 1 | bulk | 478 | 0 | 1973 | 0.17 | 0.00 | 783.83 | 0.08 | 2.76% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/outage-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/outage-seed-42-push-priority-1/run.json>) |
| go | outage | push/priority | 42 | 1 | critical | 22 | 0 | 23854 | 0.74 | 0.01 | 782.01 | 0.02 | -5.05% | 22 | 0 | [off](<data/diagnostic-g7/go/off/outage-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/outage-seed-42-push-priority-1/run.json>) |
| go | outage | push/priority | 42 | 1 | bulk | 478 | 0 | 148536 | 0.71 | 0.00 | 793.78 | 0.18 | -4.63% | 478 | 0 | [off](<data/diagnostic-g7/go/off/outage-seed-42-push-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/outage-seed-42-push-priority-1/run.json>) |
| cpp | outage | credit/fifo | 42 | 1 | critical | 22 | 0 | 396 | 0.18 | 0.00 | 748.43 | 0.00 | -4.13% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/outage-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/outage-seed-42-credit-fifo-1/run.json>) |
| cpp | outage | credit/fifo | 42 | 1 | bulk | 478 | 0 | 1480 | 0.18 | 0.00 | 769.90 | 0.09 | -4.60% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/outage-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/outage-seed-42-credit-fifo-1/run.json>) |
| go | outage | credit/fifo | 42 | 1 | critical | 22 | 0 | 14096 | 0.75 | 0.00 | 806.07 | 0.01 | 4.18% | 22 | 0 | [off](<data/diagnostic-g7/go/off/outage-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/outage-seed-42-credit-fifo-1/run.json>) |
| go | outage | credit/fifo | 42 | 1 | bulk | 478 | 0 | 77668 | 0.75 | 0.00 | 835.59 | 0.21 | 3.71% | 478 | 0 | [off](<data/diagnostic-g7/go/off/outage-seed-42-credit-fifo-1/run.json>) / [on](<data/diagnostic-g7/go/on/outage-seed-42-credit-fifo-1/run.json>) |
| cpp | outage | credit/priority | 42 | 1 | critical | 22 | 0 | 593 | 0.14 | 0.00 | 765.30 | 0.00 | -0.79% | 22 | 0 | [off](<data/diagnostic-g7/cpp/off/outage-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/outage-seed-42-credit-priority-1/run.json>) |
| cpp | outage | credit/priority | 42 | 1 | bulk | 478 | 0 | 2465 | 0.17 | 0.00 | 774.64 | 0.08 | -1.19% | 478 | 0 | [off](<data/diagnostic-g7/cpp/off/outage-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/cpp/on/outage-seed-42-credit-priority-1/run.json>) |
| go | outage | credit/priority | 42 | 1 | critical | 22 | 0 | 40608 | 0.74 | 0.00 | 802.27 | 0.02 | -0.74% | 22 | 0 | [off](<data/diagnostic-g7/go/off/outage-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/outage-seed-42-credit-priority-1/run.json>) |
| go | outage | credit/priority | 42 | 1 | bulk | 478 | 0 | 142915 | 0.72 | 0.00 | 814.64 | 0.17 | -0.55% | 478 | 0 | [off](<data/diagnostic-g7/go/off/outage-seed-42-credit-priority-1/run.json>) / [on](<data/diagnostic-g7/go/on/outage-seed-42-credit-priority-1/run.json>) |

Diagnostic stage shares below use the same completed, sign-resolved messages as the duration table. Each percentage is the sum of that stage duration divided by the sum of scheduled-to-producer-terminal latency for those messages; they are descriptive diagnostics, not components of baseline confidence intervals.

| Implementation | Scenario | Mode | Seed | Repeat | Class | n | Lateness | Creation→enqueue | Queue | Preparation/connect | Total pre-send |
|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| cpp | steady | push/fifo | 42 | 1 | critical | 22 | 23.82% | 0.06% | 10.71% | 0.61% | 35.19% |
| cpp | steady | push/fifo | 42 | 1 | bulk | 478 | 2.28% | 0.01% | 0.90% | 0.68% | 3.87% |
| go | steady | push/fifo | 42 | 1 | critical | 22 | 27.11% | 0.16% | 0.38% | 0.17% | 27.82% |
| go | steady | push/fifo | 42 | 1 | bulk | 478 | 5.87% | 0.05% | 0.13% | 1.67% | 7.72% |
| cpp | steady | push/priority | 42 | 1 | critical | 22 | 13.26% | 0.06% | 10.66% | 0.64% | 24.63% |
| cpp | steady | push/priority | 42 | 1 | bulk | 478 | 1.98% | 0.01% | 1.38% | 1.03% | 4.41% |
| go | steady | push/priority | 42 | 1 | critical | 22 | 20.75% | 0.14% | 0.47% | 0.13% | 21.48% |
| go | steady | push/priority | 42 | 1 | bulk | 478 | 5.72% | 0.03% | 0.14% | 1.65% | 7.54% |
| cpp | steady | credit/fifo | 42 | 1 | critical | 22 | 12.79% | 0.04% | 8.12% | 0.55% | 21.51% |
| cpp | steady | credit/fifo | 42 | 1 | bulk | 478 | 1.57% | 0.01% | 1.05% | 0.75% | 3.38% |
| go | steady | credit/fifo | 42 | 1 | critical | 22 | 20.77% | 0.15% | 0.44% | 0.17% | 21.53% |
| go | steady | credit/fifo | 42 | 1 | bulk | 478 | 5.97% | 0.04% | 0.12% | 1.76% | 7.89% |
| cpp | steady | credit/priority | 42 | 1 | critical | 22 | 14.11% | 0.05% | 9.49% | 0.48% | 24.13% |
| cpp | steady | credit/priority | 42 | 1 | bulk | 478 | 2.10% | 0.01% | 1.31% | 0.96% | 4.38% |
| go | steady | credit/priority | 42 | 1 | critical | 22 | 20.31% | 0.17% | 0.39% | 0.16% | 21.03% |
| go | steady | credit/priority | 42 | 1 | bulk | 478 | 5.90% | 0.03% | 0.12% | 1.53% | 7.58% |
| cpp | burst | push/fifo | 42 | 1 | critical | 34 | 0.02% | 0.00% | 90.54% | 0.00% | 90.56% |
| cpp | burst | push/fifo | 42 | 1 | bulk | 667 | 0.02% | 0.00% | 87.76% | 0.01% | 87.79% |
| go | burst | push/fifo | 42 | 1 | critical | 34 | 0.07% | 0.00% | 90.36% | 0.00% | 90.43% |
| go | burst | push/fifo | 42 | 1 | bulk | 667 | 0.07% | 0.00% | 87.24% | 0.02% | 87.34% |
| cpp | burst | push/priority | 42 | 1 | critical | 34 | 0.02% | 0.00% | 98.71% | 0.00% | 98.73% |
| cpp | burst | push/priority | 42 | 1 | bulk | 667 | 0.02% | 0.00% | 87.06% | 0.01% | 87.09% |
| go | burst | push/priority | 42 | 1 | critical | 34 | 0.08% | 0.00% | 98.21% | 0.00% | 98.29% |
| go | burst | push/priority | 42 | 1 | bulk | 667 | 0.08% | 0.00% | 86.55% | 0.02% | 86.65% |
| cpp | burst | credit/fifo | 42 | 1 | critical | 34 | 0.02% | 0.00% | 90.52% | 0.00% | 90.54% |
| cpp | burst | credit/fifo | 42 | 1 | bulk | 667 | 0.02% | 0.00% | 87.59% | 0.01% | 87.62% |
| go | burst | credit/fifo | 42 | 1 | critical | 34 | 0.07% | 0.00% | 90.39% | 0.00% | 90.46% |
| go | burst | credit/fifo | 42 | 1 | bulk | 667 | 0.08% | 0.00% | 87.21% | 0.02% | 87.30% |
| cpp | burst | credit/priority | 42 | 1 | critical | 34 | 0.03% | 0.00% | 98.64% | 0.00% | 98.66% |
| cpp | burst | credit/priority | 42 | 1 | bulk | 667 | 0.02% | 0.00% | 86.93% | 0.01% | 86.97% |
| go | burst | credit/priority | 42 | 1 | critical | 34 | 0.08% | 0.00% | 98.09% | 0.00% | 98.17% |
| go | burst | credit/priority | 42 | 1 | bulk | 667 | 0.07% | 0.00% | 86.82% | 0.02% | 86.92% |
| cpp | slow | push/fifo | 42 | 1 | critical | 22 | 0.01% | 0.00% | 89.38% | 0.00% | 89.39% |
| cpp | slow | push/fifo | 42 | 1 | bulk | 478 | 0.02% | 0.00% | 82.37% | 0.01% | 82.40% |
| go | slow | push/fifo | 42 | 1 | critical | 22 | 0.10% | 0.00% | 88.95% | 0.00% | 89.05% |
| go | slow | push/fifo | 42 | 1 | bulk | 478 | 0.09% | 0.00% | 82.36% | 0.02% | 82.47% |
| cpp | slow | push/priority | 42 | 1 | critical | 22 | 0.02% | 0.00% | 98.79% | 0.00% | 98.82% |
| cpp | slow | push/priority | 42 | 1 | bulk | 478 | 0.02% | 0.00% | 82.46% | 0.01% | 82.50% |
| go | slow | push/priority | 42 | 1 | critical | 22 | 0.10% | 0.00% | 97.98% | 0.00% | 98.09% |
| go | slow | push/priority | 42 | 1 | bulk | 478 | 0.08% | 0.00% | 82.45% | 0.03% | 82.56% |
| cpp | slow | credit/fifo | 42 | 1 | critical | 22 | 0.02% | 0.00% | 89.13% | 0.00% | 89.15% |
| cpp | slow | credit/fifo | 42 | 1 | bulk | 478 | 0.02% | 0.00% | 82.49% | 0.01% | 82.52% |
| go | slow | credit/fifo | 42 | 1 | critical | 22 | 0.10% | 0.00% | 88.66% | 0.00% | 88.76% |
| go | slow | credit/fifo | 42 | 1 | bulk | 478 | 0.09% | 0.00% | 81.68% | 0.03% | 81.80% |
| cpp | slow | credit/priority | 42 | 1 | critical | 22 | 0.03% | 0.00% | 97.71% | 0.00% | 97.74% |
| cpp | slow | credit/priority | 42 | 1 | bulk | 478 | 0.03% | 0.00% | 81.96% | 0.01% | 82.00% |
| go | slow | credit/priority | 42 | 1 | critical | 22 | 0.11% | 0.00% | 97.47% | 0.00% | 97.58% |
| go | slow | credit/priority | 42 | 1 | bulk | 478 | 0.08% | 0.00% | 81.59% | 0.02% | 81.70% |
| cpp | outage | push/fifo | 42 | 1 | critical | 22 | 0.01% | 0.00% | 90.23% | 0.00% | 90.25% |
| cpp | outage | push/fifo | 42 | 1 | bulk | 478 | 0.01% | 0.00% | 83.46% | 0.01% | 83.48% |
| go | outage | push/fifo | 42 | 1 | critical | 22 | 0.07% | 0.00% | 90.14% | 0.00% | 90.21% |
| go | outage | push/fifo | 42 | 1 | bulk | 478 | 0.07% | 0.00% | 83.81% | 0.01% | 83.89% |
| cpp | outage | push/priority | 42 | 1 | critical | 22 | 0.02% | 0.00% | 99.12% | 0.00% | 99.13% |
| cpp | outage | push/priority | 42 | 1 | bulk | 478 | 0.02% | 0.00% | 83.59% | 0.01% | 83.62% |
| go | outage | push/priority | 42 | 1 | critical | 22 | 0.09% | 0.00% | 98.56% | 0.00% | 98.65% |
| go | outage | push/priority | 42 | 1 | bulk | 478 | 0.07% | 0.00% | 83.58% | 0.02% | 83.67% |
| cpp | outage | credit/fifo | 42 | 1 | critical | 22 | 0.02% | 0.00% | 90.49% | 0.00% | 90.52% |
| cpp | outage | credit/fifo | 42 | 1 | bulk | 478 | 0.02% | 0.00% | 83.51% | 0.01% | 83.54% |
| go | outage | credit/fifo | 42 | 1 | critical | 22 | 0.08% | 0.00% | 90.49% | 0.00% | 90.58% |
| go | outage | credit/fifo | 42 | 1 | bulk | 478 | 0.08% | 0.00% | 84.33% | 0.02% | 84.43% |
| cpp | outage | credit/priority | 42 | 1 | critical | 22 | 0.02% | 0.00% | 98.61% | 0.00% | 98.63% |
| cpp | outage | credit/priority | 42 | 1 | bulk | 478 | 0.02% | 0.00% | 83.50% | 0.01% | 83.53% |
| go | outage | credit/priority | 42 | 1 | critical | 22 | 0.09% | 0.00% | 98.21% | 0.00% | 98.30% |
| go | outage | credit/priority | 42 | 1 | bulk | 478 | 0.07% | 0.00% | 84.02% | 0.02% | 84.11% |

[Diagnostic manifest and trace references](<data/diagnostic-g7/event-diagnostics.json>). From the repository root, export the validated event-on messages with:

```sh
python3 scripts/export_events.py --input compare/data/diagnostic-g7 --output diagnostic-messages.csv
```

The exported scheduled timestamp is the intended offer time; completed is sink service completion, and terminal is the producer-observed outcome. The export contains diagnostic messages only, not the uninstrumented baseline or tail trials. Missing events remain blank.

[Validated diagnostic per-message CSV](<data/diagnostic-g7-events.csv>) — 17608 message rows; SHA-256 `39d2c9967d7679d87655816948aaa4a645aa3b49f1cc9dbd2bd76a691f961a4d`. The file matched a freshly regenerated export of the validated traces.


![Diagnostic producer stage breakdown](diagnostic-stages.svg)


## Engineering measurements

Git HEAD was unavailable during the engineering run. A caller-declared source revision, if present, is unverified.

The original C++ source commit `e84aa083463aec844ccb0a7211eeaf0b68dea087` is caller-declared and was not verified against Git during this measurement.

Separate build and test measurements; C++ inventory/build use the supplied original source snapshot, while Go inventory/build use the current Go source. Source inventories exclude tests and generated files. Code-bearing lines are a lexical approximation, not AST statements. Build timing includes CMake configure for C++ and a fresh Go build cache; these are different workflows. Fresh `--help` process timings do not control OS cache state and are not cold-start measurements.

[Engineering manifest and hashed command logs](<data/engineering-g7/engineering.json>)

| Implementation | Source files | Physical lines | Nonblank lines | Approx. code-bearing lines | Fresh build s | Rebuilt hash matches measured binary | Startup median ms (n) | Image bytes | Image binary matches measured binary |
|---|---:|---:|---:|---:|---:|---|---:|---:|---|
| cpp | 9 | 655 | 644 | 637 | 3.50 | true | 5.58 (5) | 117643925 | true |
| go | 12 | 1819 | 1709 | 1645 | 20.58 | true | 4.69 (5) | 16479154 | false |

Image inspection and extracted-binary identities are caller-supplied evidence; a nonmatching image is not the frozen benchmark binary. The repository’s C++ runtime Dockerfile uses an Ubuntu base; its Go Dockerfile uses a scratch base with a statically built executable. These packaging choices affect image sizes, and image inspection alone does not establish which Dockerfiles were used. Build hashes may differ because compiler, linker, path or embedded version metadata differs; no identity is inferred from source alone.

| Test workload | Count | Wall seconds |
|---|---:|---:|
| C++ core assertions reported by binary | 18 | 0.01 |
| C++ shared Python unittest methods run (skipped 9) | 52 | 12.16 |
| Go top-level tests passed / failed / skipped | 69 / 0 / 3 | 9.68 |
| Go subtests passed / failed / skipped (included in above Go run time) | 52 / 0 / 0 | included above |
| Go fuzz_targets passed / failed / skipped (included in above Go run time) | 1 / 0 / 0 | included above |
| Go fuzz_seed_cases passed / failed / skipped (included in above Go run time) | 3 / 0 / 0 | included above |
| Go real-process Python suite go_python_test_network (skipped 0) | 11 | 8.77 |
| Go real-process Python suite go_python_test_scheduling (skipped 0) | 3 | 0.59 |
| Go real-process Python suite go_python_test_service_priority (skipped 0) | 2 | 0.32 |

Counts describe different test units and are not a direct measure of test quality or equivalent coverage. Go tests ran after the fresh Go build, so the build cache was partly warm.


## Evidence and limits

The uninstrumented baseline records intended/send/end timestamps only. Its individual creation, enqueue, scheduling, receive and sink-completion stages were not collected. Separate diagnostic events must not be substituted into baseline confidence intervals; different process timestamp epochs are not assumed interchangeable.

The separate sweep has only one run per offered rate and cannot establish a universal capacity. Combined simultaneous peak resident memory is unavailable; per-process wait4 peaks are not additive. Cold-cache startup is not measured.

Tail extension: execution_completed; the original scenarios have not been lengthened by this report.

| Implementation | Scenario | Mode | Seed | Repeat | Completed | Drops | Unknown | Evidence |
|---|---|---|---:|---:|---:|---:|---:|---|
| cpp | burst | push/fifo | 42 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-push-fifo-3/run.json>) |
| go | burst | push/fifo | 42 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-push-fifo-3/run.json>) |
| cpp | outage | credit/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-credit-fifo-1/run.json>) |
| go | outage | credit/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-credit-fifo-1/run.json>) |
| cpp | slow | credit/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-credit-fifo-3/run.json>) |
| go | slow | credit/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-credit-fifo-3/run.json>) |
| cpp | burst | push/priority | 2026 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-push-priority-1/run.json>) |
| go | burst | push/priority | 2026 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-push-priority-1/run.json>) |
| cpp | burst | credit/fifo | 2026 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-credit-fifo-1/run.json>) |
| go | burst | credit/fifo | 2026 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-credit-fifo-1/run.json>) |
| cpp | outage | credit/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-credit-priority-3/run.json>) |
| go | outage | credit/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-credit-priority-3/run.json>) |
| cpp | slow | push/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-push-fifo-1/run.json>) |
| go | slow | push/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-push-fifo-1/run.json>) |
| cpp | burst | credit/priority | 7 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-credit-priority-2/run.json>) |
| go | burst | credit/priority | 7 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-credit-priority-2/run.json>) |
| cpp | outage | push/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-push-fifo-2/run.json>) |
| go | outage | push/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-push-fifo-2/run.json>) |
| cpp | burst | push/fifo | 42 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-push-fifo-1/run.json>) |
| go | burst | push/fifo | 42 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-push-fifo-1/run.json>) |
| cpp | slow | credit/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-credit-priority-3/run.json>) |
| go | slow | credit/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-credit-priority-3/run.json>) |
| cpp | burst | credit/priority | 42 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-credit-priority-1/run.json>) |
| go | burst | credit/priority | 42 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-credit-priority-1/run.json>) |
| cpp | burst | credit/priority | 42 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-credit-priority-2/run.json>) |
| go | burst | credit/priority | 42 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-credit-priority-2/run.json>) |
| cpp | burst | push/fifo | 2026 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-push-fifo-1/run.json>) |
| go | burst | push/fifo | 2026 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-push-fifo-1/run.json>) |
| cpp | outage | credit/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-credit-fifo-3/run.json>) |
| go | outage | credit/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-credit-fifo-3/run.json>) |
| cpp | steady | credit/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-credit-priority-1/run.json>) |
| go | steady | credit/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-credit-priority-1/run.json>) |
| cpp | outage | credit/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-credit-priority-2/run.json>) |
| go | outage | credit/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-credit-priority-2/run.json>) |
| cpp | slow | push/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-push-fifo-1/run.json>) |
| go | slow | push/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-push-fifo-1/run.json>) |
| cpp | slow | push/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-push-priority-3/run.json>) |
| go | slow | push/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-push-priority-3/run.json>) |
| cpp | burst | push/fifo | 7 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-push-fifo-3/run.json>) |
| go | burst | push/fifo | 7 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-push-fifo-3/run.json>) |
| cpp | outage | credit/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-credit-fifo-2/run.json>) |
| go | outage | credit/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-credit-fifo-2/run.json>) |
| cpp | steady | push/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-push-fifo-2/run.json>) |
| go | steady | push/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-push-fifo-2/run.json>) |
| cpp | slow | push/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-push-fifo-3/run.json>) |
| go | slow | push/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-push-fifo-3/run.json>) |
| cpp | slow | credit/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-credit-fifo-1/run.json>) |
| go | slow | credit/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-credit-fifo-1/run.json>) |
| cpp | steady | credit/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-credit-priority-3/run.json>) |
| go | steady | credit/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-credit-priority-3/run.json>) |
| cpp | outage | push/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-push-priority-1/run.json>) |
| go | outage | push/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-push-priority-1/run.json>) |
| cpp | outage | credit/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-credit-fifo-2/run.json>) |
| go | outage | credit/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-credit-fifo-2/run.json>) |
| cpp | slow | credit/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-credit-priority-1/run.json>) |
| go | slow | credit/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-credit-priority-1/run.json>) |
| cpp | outage | push/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-push-priority-3/run.json>) |
| go | outage | push/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-push-priority-3/run.json>) |
| cpp | steady | credit/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-credit-fifo-1/run.json>) |
| go | steady | credit/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-credit-fifo-1/run.json>) |
| cpp | outage | push/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-push-priority-2/run.json>) |
| go | outage | push/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-push-priority-2/run.json>) |
| cpp | slow | credit/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-credit-priority-2/run.json>) |
| go | slow | credit/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-credit-priority-2/run.json>) |
| cpp | burst | credit/fifo | 7 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-credit-fifo-3/run.json>) |
| go | burst | credit/fifo | 7 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-credit-fifo-3/run.json>) |
| cpp | outage | credit/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-credit-fifo-1/run.json>) |
| go | outage | credit/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-credit-fifo-1/run.json>) |
| cpp | slow | push/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-push-priority-1/run.json>) |
| go | slow | push/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-push-priority-1/run.json>) |
| cpp | steady | push/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-push-priority-2/run.json>) |
| go | steady | push/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-push-priority-2/run.json>) |
| cpp | burst | credit/priority | 7 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-credit-priority-3/run.json>) |
| go | burst | credit/priority | 7 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-credit-priority-3/run.json>) |
| cpp | burst | credit/fifo | 2026 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-credit-fifo-2/run.json>) |
| go | burst | credit/fifo | 2026 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-credit-fifo-2/run.json>) |
| cpp | burst | credit/priority | 2026 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-credit-priority-3/run.json>) |
| go | burst | credit/priority | 2026 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-credit-priority-3/run.json>) |
| cpp | burst | credit/priority | 7 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-credit-priority-1/run.json>) |
| go | burst | credit/priority | 7 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-credit-priority-1/run.json>) |
| cpp | outage | push/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-push-fifo-3/run.json>) |
| go | outage | push/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-push-fifo-3/run.json>) |
| cpp | outage | push/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-push-priority-1/run.json>) |
| go | outage | push/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-push-priority-1/run.json>) |
| cpp | burst | push/fifo | 7 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-push-fifo-1/run.json>) |
| go | burst | push/fifo | 7 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-push-fifo-1/run.json>) |
| cpp | outage | push/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-push-fifo-3/run.json>) |
| go | outage | push/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-push-fifo-3/run.json>) |
| cpp | steady | push/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-push-fifo-2/run.json>) |
| go | steady | push/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-push-fifo-2/run.json>) |
| cpp | outage | credit/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-credit-fifo-2/run.json>) |
| go | outage | credit/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-credit-fifo-2/run.json>) |
| cpp | steady | credit/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-credit-fifo-2/run.json>) |
| go | steady | credit/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-credit-fifo-2/run.json>) |
| cpp | outage | push/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-push-priority-3/run.json>) |
| go | outage | push/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-push-priority-3/run.json>) |
| cpp | steady | push/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-push-fifo-3/run.json>) |
| go | steady | push/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-push-fifo-3/run.json>) |
| cpp | outage | credit/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-credit-fifo-3/run.json>) |
| go | outage | credit/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-credit-fifo-3/run.json>) |
| cpp | steady | push/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-push-fifo-1/run.json>) |
| go | steady | push/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-push-fifo-1/run.json>) |
| cpp | burst | push/priority | 2026 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-push-priority-2/run.json>) |
| go | burst | push/priority | 2026 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-push-priority-2/run.json>) |
| cpp | burst | push/priority | 42 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-push-priority-2/run.json>) |
| go | burst | push/priority | 42 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-push-priority-2/run.json>) |
| cpp | slow | push/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-push-priority-2/run.json>) |
| go | slow | push/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-push-priority-2/run.json>) |
| cpp | slow | credit/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-credit-priority-3/run.json>) |
| go | slow | credit/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-credit-priority-3/run.json>) |
| cpp | steady | push/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-push-priority-3/run.json>) |
| go | steady | push/priority | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-push-priority-3/run.json>) |
| cpp | outage | push/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-push-priority-3/run.json>) |
| go | outage | push/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-push-priority-3/run.json>) |
| cpp | slow | credit/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-credit-fifo-3/run.json>) |
| go | slow | credit/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-credit-fifo-3/run.json>) |
| cpp | burst | push/fifo | 42 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-push-fifo-2/run.json>) |
| go | burst | push/fifo | 42 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-push-fifo-2/run.json>) |
| cpp | steady | push/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-push-priority-3/run.json>) |
| go | steady | push/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-push-priority-3/run.json>) |
| cpp | slow | push/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-push-priority-2/run.json>) |
| go | slow | push/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-push-priority-2/run.json>) |
| cpp | slow | push/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-push-fifo-2/run.json>) |
| go | slow | push/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-push-fifo-2/run.json>) |
| cpp | slow | credit/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-credit-priority-1/run.json>) |
| go | slow | credit/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-credit-priority-1/run.json>) |
| cpp | steady | credit/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-credit-priority-2/run.json>) |
| go | steady | credit/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-credit-priority-2/run.json>) |
| cpp | steady | credit/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-credit-fifo-1/run.json>) |
| go | steady | credit/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-credit-fifo-1/run.json>) |
| cpp | steady | push/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-push-priority-1/run.json>) |
| go | steady | push/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-push-priority-1/run.json>) |
| cpp | steady | credit/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-credit-priority-2/run.json>) |
| go | steady | credit/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-credit-priority-2/run.json>) |
| cpp | outage | credit/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-credit-priority-3/run.json>) |
| go | outage | credit/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-credit-priority-3/run.json>) |
| cpp | slow | credit/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-credit-priority-1/run.json>) |
| go | slow | credit/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-credit-priority-1/run.json>) |
| cpp | burst | push/priority | 7 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-push-priority-3/run.json>) |
| go | burst | push/priority | 7 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-push-priority-3/run.json>) |
| cpp | outage | push/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-push-fifo-2/run.json>) |
| go | outage | push/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-push-fifo-2/run.json>) |
| cpp | slow | push/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-push-priority-1/run.json>) |
| go | slow | push/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-push-priority-1/run.json>) |
| cpp | slow | credit/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-credit-fifo-2/run.json>) |
| go | slow | credit/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-credit-fifo-2/run.json>) |
| cpp | outage | credit/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-credit-priority-1/run.json>) |
| go | outage | credit/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-credit-priority-1/run.json>) |
| cpp | slow | credit/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-credit-fifo-1/run.json>) |
| go | slow | credit/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-credit-fifo-1/run.json>) |
| cpp | slow | credit/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-credit-priority-2/run.json>) |
| go | slow | credit/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-credit-priority-2/run.json>) |
| cpp | slow | push/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-push-priority-2/run.json>) |
| go | slow | push/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-push-priority-2/run.json>) |
| cpp | outage | push/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-push-fifo-3/run.json>) |
| go | outage | push/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-push-fifo-3/run.json>) |
| cpp | slow | push/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-push-priority-1/run.json>) |
| go | slow | push/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-push-priority-1/run.json>) |
| cpp | steady | credit/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-credit-priority-3/run.json>) |
| go | steady | credit/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-credit-priority-3/run.json>) |
| cpp | slow | credit/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-credit-fifo-3/run.json>) |
| go | slow | credit/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-credit-fifo-3/run.json>) |
| cpp | outage | credit/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-credit-fifo-3/run.json>) |
| go | outage | credit/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-credit-fifo-3/run.json>) |
| cpp | steady | credit/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-credit-fifo-1/run.json>) |
| go | steady | credit/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-credit-fifo-1/run.json>) |
| cpp | slow | push/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-push-fifo-2/run.json>) |
| go | slow | push/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-push-fifo-2/run.json>) |
| cpp | burst | push/priority | 7 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-push-priority-2/run.json>) |
| go | burst | push/priority | 7 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-push-priority-2/run.json>) |
| cpp | slow | push/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-push-fifo-2/run.json>) |
| go | slow | push/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-push-fifo-2/run.json>) |
| cpp | slow | push/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-push-fifo-3/run.json>) |
| go | slow | push/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-push-fifo-3/run.json>) |
| cpp | burst | push/fifo | 7 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-push-fifo-2/run.json>) |
| go | burst | push/fifo | 7 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-push-fifo-2/run.json>) |
| cpp | outage | credit/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-credit-priority-1/run.json>) |
| go | outage | credit/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-credit-priority-1/run.json>) |
| cpp | steady | push/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-push-priority-2/run.json>) |
| go | steady | push/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-push-priority-2/run.json>) |
| cpp | slow | credit/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-credit-priority-3/run.json>) |
| go | slow | credit/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-credit-priority-3/run.json>) |
| cpp | steady | push/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-push-priority-1/run.json>) |
| go | steady | push/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-push-priority-1/run.json>) |
| cpp | burst | credit/priority | 42 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-credit-priority-3/run.json>) |
| go | burst | credit/priority | 42 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-credit-priority-3/run.json>) |
| cpp | burst | credit/fifo | 42 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-credit-fifo-2/run.json>) |
| go | burst | credit/fifo | 42 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-credit-fifo-2/run.json>) |
| cpp | slow | credit/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-credit-fifo-1/run.json>) |
| go | slow | credit/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-credit-fifo-1/run.json>) |
| cpp | steady | push/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-push-fifo-3/run.json>) |
| go | steady | push/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-push-fifo-3/run.json>) |
| cpp | steady | credit/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-credit-priority-1/run.json>) |
| go | steady | credit/priority | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-credit-priority-1/run.json>) |
| cpp | slow | push/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-push-fifo-3/run.json>) |
| go | slow | push/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-push-fifo-3/run.json>) |
| cpp | burst | push/fifo | 2026 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-push-fifo-3/run.json>) |
| go | burst | push/fifo | 2026 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-push-fifo-3/run.json>) |
| cpp | burst | push/priority | 7 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-push-priority-1/run.json>) |
| go | burst | push/priority | 7 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-push-priority-1/run.json>) |
| cpp | steady | push/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-push-priority-1/run.json>) |
| go | steady | push/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-push-priority-1/run.json>) |
| cpp | burst | push/priority | 42 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-push-priority-1/run.json>) |
| go | burst | push/priority | 42 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-push-priority-1/run.json>) |
| cpp | steady | push/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-push-priority-3/run.json>) |
| go | steady | push/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-push-priority-3/run.json>) |
| cpp | steady | push/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-push-priority-2/run.json>) |
| go | steady | push/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-push-priority-2/run.json>) |
| cpp | outage | push/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-push-fifo-2/run.json>) |
| go | outage | push/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-push-fifo-2/run.json>) |
| cpp | outage | push/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-push-fifo-1/run.json>) |
| go | outage | push/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-push-fifo-1/run.json>) |
| cpp | steady | credit/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-credit-priority-1/run.json>) |
| go | steady | credit/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-credit-priority-1/run.json>) |
| cpp | steady | credit/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-credit-fifo-2/run.json>) |
| go | steady | credit/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-credit-fifo-2/run.json>) |
| cpp | outage | push/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-push-priority-2/run.json>) |
| go | outage | push/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-push-priority-2/run.json>) |
| cpp | burst | push/fifo | 2026 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-push-fifo-2/run.json>) |
| go | burst | push/fifo | 2026 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-push-fifo-2/run.json>) |
| cpp | burst | credit/fifo | 7 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-credit-fifo-1/run.json>) |
| go | burst | credit/fifo | 7 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-credit-fifo-1/run.json>) |
| cpp | outage | push/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-push-priority-2/run.json>) |
| go | outage | push/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-push-priority-2/run.json>) |
| cpp | steady | credit/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-credit-fifo-3/run.json>) |
| go | steady | credit/fifo | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-credit-fifo-3/run.json>) |
| cpp | outage | push/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-push-priority-1/run.json>) |
| go | outage | push/priority | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-push-priority-1/run.json>) |
| cpp | slow | credit/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-credit-fifo-2/run.json>) |
| go | slow | credit/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-credit-fifo-2/run.json>) |
| cpp | steady | push/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-push-fifo-1/run.json>) |
| go | steady | push/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-push-fifo-1/run.json>) |
| cpp | outage | push/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-push-fifo-1/run.json>) |
| go | outage | push/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-push-fifo-1/run.json>) |
| cpp | slow | credit/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-credit-priority-2/run.json>) |
| go | slow | credit/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-credit-priority-2/run.json>) |
| cpp | outage | credit/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-credit-priority-1/run.json>) |
| go | outage | credit/priority | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-credit-priority-1/run.json>) |
| cpp | slow | push/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-42-push-fifo-1/run.json>) |
| go | slow | push/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-42-push-fifo-1/run.json>) |
| cpp | outage | credit/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-credit-priority-2/run.json>) |
| go | outage | credit/priority | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-credit-priority-2/run.json>) |
| cpp | outage | credit/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-credit-priority-3/run.json>) |
| go | outage | credit/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-credit-priority-3/run.json>) |
| cpp | burst | push/priority | 2026 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-push-priority-3/run.json>) |
| go | burst | push/priority | 2026 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-push-priority-3/run.json>) |
| cpp | burst | credit/priority | 2026 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-credit-priority-1/run.json>) |
| go | burst | credit/priority | 2026 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-credit-priority-1/run.json>) |
| cpp | slow | push/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-2026-push-priority-3/run.json>) |
| go | slow | push/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-2026-push-priority-3/run.json>) |
| cpp | slow | push/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-push-priority-3/run.json>) |
| go | slow | push/priority | 7 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-push-priority-3/run.json>) |
| cpp | slow | credit/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/slow-seed-7-credit-fifo-2/run.json>) |
| go | slow | credit/fifo | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/slow-seed-7-credit-fifo-2/run.json>) |
| cpp | burst | push/priority | 42 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-push-priority-3/run.json>) |
| go | burst | push/priority | 42 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-push-priority-3/run.json>) |
| cpp | outage | credit/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-2026-credit-priority-2/run.json>) |
| go | outage | credit/priority | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-2026-credit-priority-2/run.json>) |
| cpp | outage | credit/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-42-credit-fifo-1/run.json>) |
| go | outage | credit/fifo | 42 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-42-credit-fifo-1/run.json>) |
| cpp | burst | credit/fifo | 42 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-credit-fifo-3/run.json>) |
| go | burst | credit/fifo | 42 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-credit-fifo-3/run.json>) |
| cpp | burst | credit/fifo | 7 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-7-credit-fifo-2/run.json>) |
| go | burst | credit/fifo | 7 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-7-credit-fifo-2/run.json>) |
| cpp | steady | credit/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-credit-fifo-3/run.json>) |
| go | steady | credit/fifo | 42 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-credit-fifo-3/run.json>) |
| cpp | steady | push/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-push-fifo-2/run.json>) |
| go | steady | push/fifo | 2026 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-push-fifo-2/run.json>) |
| cpp | steady | push/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-push-fifo-3/run.json>) |
| go | steady | push/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-push-fifo-3/run.json>) |
| cpp | outage | push/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/outage-seed-7-push-fifo-1/run.json>) |
| go | outage | push/fifo | 7 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/outage-seed-7-push-fifo-1/run.json>) |
| cpp | steady | credit/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-42-credit-fifo-2/run.json>) |
| go | steady | credit/fifo | 42 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-42-credit-fifo-2/run.json>) |
| cpp | steady | credit/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-credit-fifo-3/run.json>) |
| go | steady | credit/fifo | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-credit-fifo-3/run.json>) |
| cpp | steady | credit/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-credit-priority-3/run.json>) |
| go | steady | credit/priority | 2026 | 3 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-credit-priority-3/run.json>) |
| cpp | burst | credit/fifo | 42 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-42-credit-fifo-1/run.json>) |
| go | burst | credit/fifo | 42 | 1 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-42-credit-fifo-1/run.json>) |
| cpp | burst | credit/fifo | 2026 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-credit-fifo-3/run.json>) |
| go | burst | credit/fifo | 2026 | 3 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-credit-fifo-3/run.json>) |
| cpp | burst | credit/priority | 2026 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/cpp/burst-seed-2026-credit-priority-2/run.json>) |
| go | burst | credit/priority | 2026 | 2 | 701 | 0 | 0 | [run metadata](<data/full-g7/go/burst-seed-2026-credit-priority-2/run.json>) |
| cpp | steady | push/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-2026-push-fifo-1/run.json>) |
| go | steady | push/fifo | 2026 | 1 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-2026-push-fifo-1/run.json>) |
| cpp | steady | credit/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/cpp/steady-seed-7-credit-priority-2/run.json>) |
| go | steady | credit/priority | 7 | 2 | 500 | 0 | 0 | [run metadata](<data/full-g7/go/steady-seed-7-credit-priority-2/run.json>) |

![Latency CDFs](latency-cdf.svg)

![Priority effect confidence intervals](priority-effects.svg)

![Pre-send share](pre-send.svg)

![Per-role peak RSS](resources.svg)

![CPU per 1,000 completions](cpu.svg)

![Go GC pauses](gc.svg)
