# Subagent Fabrication Log

Records every subagent claim that failed verification.

| Date | Claim | Failure |
|------|-------|---------|
| 2026-10-20 16:51:47 | --file-exists /tmp/nonexistent.py | FABRICATED: /tmp/nonexistent.py does not exist |
| 2026-10-20 16:51:49 | --command "false" | FABRICATED: command exited 1:  |
| 2026-10-20 16:51:50 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-10-20 16:51:50 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-2/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-2/test_file_contains_false0/test.py does not contain "def main" |
| 2026-10-20 16:51:50 | --command "false" | FABRICATED: command exited 1:  |
| 2026-10-20 16:51:50 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-2/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-2/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-10-20 16:51:50 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-2/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-2/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-10-20 16:51:50 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-2/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-2/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-10-20 16:51:50 | --golden /tmp/pytest-of-d.scasciafratte/pytest-2/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-2/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-10-20 16:51:50 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-10-20 16:52:05 | --file-exists /tmp/nonexistent.py | FABRICATED: /tmp/nonexistent.py does not exist |
| 2026-10-20 16:52:07 | --command "false" | FABRICATED: command exited 1:  |
| 2026-10-20 16:52:08 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-10-20 16:52:08 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-3/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-3/test_file_contains_false0/test.py does not contain "def main" |
| 2026-10-20 16:52:08 | --command "false" | FABRICATED: command exited 1:  |
| 2026-10-20 16:52:08 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-3/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-3/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-10-20 16:52:08 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-3/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-3/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-10-20 16:52:08 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-3/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-3/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-10-20 16:52:08 | --golden /tmp/pytest-of-d.scasciafratte/pytest-3/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-3/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-10-20 16:52:08 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-10-20 16:54:00 | --file-exists /tmp/nonexistent.py | FABRICATED: /tmp/nonexistent.py does not exist |
| 2026-10-20 16:54:37 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-10-20 16:54:37 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-5/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-5/test_file_contains_false0/test.py does not contain "def main" |
| 2026-10-20 16:54:37 | --command "false" | FABRICATED: command exited 1:  |
| 2026-10-20 16:54:37 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-5/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-5/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-10-20 16:54:37 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-5/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-5/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-10-20 16:54:37 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-5/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-5/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-10-20 16:54:38 | --golden /tmp/pytest-of-d.scasciafratte/pytest-5/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-5/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-10-20 16:54:38 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-10 15:38:36 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-10 15:38:55 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-10 15:39:06 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-10 15:39:17 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-11 14:04:20 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:31:15 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 10:31:15 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-68/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-68/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 10:31:15 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 10:31:15 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-68/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-68/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 10:31:15 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-68/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-68/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 10:31:15 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-68/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-68/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 10:31:15 | --golden /tmp/pytest-of-d.scasciafratte/pytest-68/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-68/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 10:31:16 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 10:36:19 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:36:27 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:37:39 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:38:50 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:38:59 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:39:49 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:40:41 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:40:50 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:41:16 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:44:37 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 10:44:37 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-69/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-69/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 10:44:37 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 10:44:37 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-69/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-69/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 10:44:37 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-69/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-69/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 10:44:38 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-69/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-69/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 10:44:38 | --golden /tmp/pytest-of-d.scasciafratte/pytest-69/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-69/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 10:44:38 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 10:45:35 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:46:22 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:49:46 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 10:49:46 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-70/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-70/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 10:49:46 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 10:49:46 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-70/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-70/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 10:49:46 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-70/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-70/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 10:49:47 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-70/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-70/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 10:49:47 | --golden /tmp/pytest-of-d.scasciafratte/pytest-70/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-70/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 10:49:47 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 10:50:43 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 10:54:01 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 10:54:01 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-71/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-71/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 10:54:02 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 10:54:02 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-71/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-71/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 10:54:02 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-71/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-71/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 10:54:02 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-71/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-71/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 10:54:02 | --golden /tmp/pytest-of-d.scasciafratte/pytest-71/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-71/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 10:54:02 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 11:05:33 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 11:08:56 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 11:08:56 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-72/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-72/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 11:08:56 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 11:08:56 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-72/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-72/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 11:08:56 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-72/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-72/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 11:08:56 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-72/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-72/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 11:08:57 | --golden /tmp/pytest-of-d.scasciafratte/pytest-72/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-72/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 11:08:57 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 11:10:32 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 11:13:51 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 11:13:51 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-73/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-73/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 11:13:51 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 11:13:51 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-73/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-73/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 11:13:51 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-73/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-73/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 11:13:51 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-73/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-73/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 11:13:51 | --golden /tmp/pytest-of-d.scasciafratte/pytest-73/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-73/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 11:13:51 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 11:15:40 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 11:19:01 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 11:19:01 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-74/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-74/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 11:19:01 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 11:19:01 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-74/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-74/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 11:19:01 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-74/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-74/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 11:19:01 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-74/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-74/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 11:19:01 | --golden /tmp/pytest-of-d.scasciafratte/pytest-74/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-74/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 11:19:02 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 11:20:53 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 11:24:15 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 11:24:15 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-75/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-75/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 11:24:15 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 11:24:15 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-75/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-75/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 11:24:15 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-75/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-75/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 11:24:15 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-75/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-75/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 11:24:16 | --golden /tmp/pytest-of-d.scasciafratte/pytest-75/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-75/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 11:24:16 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 11:26:04 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 11:29:25 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 11:29:25 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-76/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-76/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 11:29:25 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 11:29:25 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-76/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-76/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 11:29:26 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-76/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-76/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 11:29:26 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-76/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-76/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 11:29:26 | --golden /tmp/pytest-of-d.scasciafratte/pytest-76/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-76/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 11:29:26 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 11:31:14 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 11:34:42 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 11:34:42 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-77/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-77/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 11:34:42 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 11:34:42 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-77/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-77/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 11:34:42 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-77/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-77/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 11:34:42 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-77/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-77/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 11:34:42 | --golden /tmp/pytest-of-d.scasciafratte/pytest-77/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-77/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 11:34:43 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 11:40:54 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 11:41:14 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 11:41:14 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-78/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-78/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 11:41:14 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 11:41:14 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-78/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-78/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 11:41:14 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-78/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-78/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 11:41:14 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-78/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-78/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 11:41:14 | --golden /tmp/pytest-of-d.scasciafratte/pytest-78/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-78/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 11:41:15 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 17:05:45 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 17:06:07 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 17:06:07 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-87/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-87/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 17:06:07 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 17:06:07 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-87/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-87/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 17:06:07 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-87/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-87/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 17:06:07 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-87/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-87/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 17:06:07 | --golden /tmp/pytest-of-d.scasciafratte/pytest-87/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-87/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 17:06:07 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
| 2026-12-14 17:08:12 | --file-exists /tmp/gbatopy/f724/phantom_rom.py | FABRICATED: /tmp/gbatopy/f724/phantom_rom.py does not exist |
| 2026-12-14 17:08:33 | --file-exists /tmp/nonexistent_12345.py | FABRICATED: /tmp/nonexistent_12345.py does not exist |
| 2026-12-14 17:08:33 | --file-contains /tmp/pytest-of-d.scasciafratte/pytest-88/test_file_contains_false0/test.py 'def main' | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-88/test_file_contains_false0/test.py does not contain "def main" |
| 2026-12-14 17:08:33 | --command "false" | FABRICATED: command exited 1:  |
| 2026-12-14 17:08:33 | --file-exists /tmp/pytest-of-d.scasciafratte/pytest-88/test_empty_file_is_fabricated0/empty.py | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-88/test_empty_file_is_fabricated0/empty.py exists but is empty (0 bytes) |
| 2026-12-14 17:08:33 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-88/test_file_size_below_min0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-88/test_file_size_below_min0/size_test.txt is 100 bytes (below minimum 500) |
| 2026-12-14 17:08:33 | --file-size /tmp/pytest-of-d.scasciafratte/pytest-88/test_file_size_above_max0/size_test.txt --min 500 --max 2000 | FABRICATED: /tmp/pytest-of-d.scasciafratte/pytest-88/test_file_size_above_max0/size_test.txt is 5000 bytes (above maximum 2000) |
| 2026-12-14 17:08:33 | --golden /tmp/pytest-of-d.scasciafratte/pytest-88/test_golden_invalid_segfault_a0/broken_golden.png | FABRICATED: golden /tmp/pytest-of-d.scasciafratte/pytest-88/test_golden_invalid_segfault_a0/broken_golden.png is 33 bytes (segfault artifact) |
| 2026-12-14 17:08:34 | --file-contains /tmp/does_not_exist_12345.py 'test' | FABRICATED: /tmp/does_not_exist_12345.py does not exist |
