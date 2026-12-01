"""Kiểm công cụ đo baseline CPU/RAM (T-5241; SPEC-resource-budget §2.6)."""

from __future__ import annotations

import json
import os
import runpy
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import xt
import xt_resource_baseline as rb

PSI_TEXT = "some avg10=0.00 avg60=0.00 avg300=0.00 total=1500\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=7\n"


def fake_reader(files: dict[str, str]) -> rb.Reader:
    def read(path: str) -> str:
        if path in files:
            return files[path]
        raise FileNotFoundError(path)

    return read


class PsiTests(unittest.TestCase):
    def test_total_reads_some_line(self) -> None:
        read = fake_reader({"/proc/pressure/cpu": PSI_TEXT})
        self.assertEqual(rb.psi_total("cpu", read), 1500)

    def test_missing_or_malformed_is_unknown(self) -> None:
        self.assertEqual(rb.psi_total("cpu", fake_reader({})), rb.UNKNOWN)
        self.assertEqual(rb.psi_total("cpu", fake_reader({"/proc/pressure/cpu": "rác"})), rb.UNKNOWN)

    def test_delta_unknown_propagates(self) -> None:
        delta = rb.psi_delta({"cpu": 10, "memory": rb.UNKNOWN}, {"cpu": 25, "memory": 3})
        self.assertEqual(delta, {"cpu": 15, "memory": rb.UNKNOWN})

    def test_snapshot_has_three_kinds(self) -> None:
        self.assertEqual(set(rb.psi_snapshot(fake_reader({}))), {"cpu", "memory", "io"})


class GrantTests(unittest.TestCase):
    def test_cgroup_quota(self) -> None:
        self.assertEqual(rb.cgroup_cpus(fake_reader({"/sys/fs/cgroup/cpu.max": "200000 100000\n"})), 2.0)

    def test_cgroup_follows_own_path_and_takes_smallest_quota(self) -> None:
        read = fake_reader(
            {
                "/proc/self/cgroup": "0::/user.slice/app.scope\n",
                "/sys/fs/cgroup/user.slice/app.scope/cpu.max": "max 100000\n",
                "/sys/fs/cgroup/user.slice/cpu.max": "300000 100000\n",
                "/sys/fs/cgroup/cpu.max": "800000 100000\n",
            }
        )
        self.assertEqual(rb.cgroup_cpus(read), 3.0)

    def test_cgroup_without_unified_line_falls_back_to_root(self) -> None:
        read = fake_reader({"/proc/self/cgroup": "1:cpu:/x\n", "/sys/fs/cgroup/cpu.max": "100000 100000\n"})
        self.assertEqual(rb.cgroup_cpus(read), 1.0)

    def test_cgroup_max_or_missing_is_unknown(self) -> None:
        self.assertEqual(rb.cgroup_cpus(fake_reader({"/sys/fs/cgroup/cpu.max": "max 100000\n"})), rb.UNKNOWN)
        self.assertEqual(rb.cgroup_cpus(fake_reader({})), rb.UNKNOWN)

    def test_cgroup_zero_period_is_unknown_not_crash(self) -> None:
        self.assertEqual(rb.cgroup_cpus(fake_reader({"/sys/fs/cgroup/cpu.max": "100 0\n"})), rb.UNKNOWN)

    def test_cgroup_path_with_dotdot_reads_only_root(self) -> None:
        read = fake_reader(
            {
                "/proc/self/cgroup": "0::/../../a\n",
                "/sys/fs/cgroup/../../a/cpu.max": "100000 100000\n",
                "/sys/fs/cgroup/cpu.max": "200000 100000\n",
            }
        )
        self.assertEqual(rb.cgroup_cpus(read), 2.0)

    def test_applied_grant_counts_affinity(self) -> None:
        with mock.patch.object(os, "sched_getaffinity", return_value={0, 1, 2}):
            grant = rb.applied_grant(fake_reader({}))
        self.assertEqual(grant, {"cpus_affinity": 3, "cgroup_cpus": rb.UNKNOWN})

    def test_effective_takes_smaller(self) -> None:
        self.assertEqual(rb.effective_cpus({"cpus_affinity": 4, "cgroup_cpus": 1.5}), 1.5)
        self.assertEqual(rb.effective_cpus({"cpus_affinity": 4, "cgroup_cpus": 9.0}), 4.0)
        self.assertEqual(rb.effective_cpus({"cpus_affinity": 4, "cgroup_cpus": rb.UNKNOWN}), 4.0)


class HostTests(unittest.TestCase):
    def test_mem_total(self) -> None:
        read = fake_reader({"/proc/meminfo": "MemTotal:       2097152 kB\n"})
        self.assertEqual(rb.mem_total_mib(read), 2048)

    def test_mem_total_unknown(self) -> None:
        self.assertEqual(rb.mem_total_mib(fake_reader({})), rb.UNKNOWN)
        self.assertEqual(rb.mem_total_mib(fake_reader({"/proc/meminfo": "x"})), rb.UNKNOWN)

    def test_host_info(self) -> None:
        info = rb.host_info(fake_reader({"/proc/sys/kernel/random/boot_id": "abc\n"}))
        self.assertEqual(info["boot_id"], "abc")
        self.assertEqual(info["mem_total_mib"], rb.UNKNOWN)
        self.assertEqual(rb.host_info(fake_reader({}))["boot_id"], rb.UNKNOWN)

    def test_git_sha(self) -> None:
        ok = mock.Mock(stdout="deadbeef\n")
        self.assertEqual(rb.git_sha(mock.Mock(return_value=ok)), "deadbeef")
        self.assertEqual(rb.git_sha(mock.Mock(return_value=mock.Mock(stdout="\n"))), rb.UNKNOWN)
        self.assertEqual(rb.git_sha(mock.Mock(side_effect=OSError)), rb.UNKNOWN)
        err = subprocess.CalledProcessError(1, "git")
        self.assertEqual(rb.git_sha(mock.Mock(side_effect=err)), rb.UNKNOWN)


class ConditionTests(unittest.TestCase):
    def test_power_online_any_mains_supply_online(self) -> None:
        files = {
            "/sys/class/power_supply/AC/type": "Mains\n",
            "/sys/class/power_supply/AC/online": "0\n",
            "/sys/class/power_supply/ucsi-source-psy-1/type": "USB\n",  # bộ sạc USB-C báo `USB`, không phải `Mains`
            "/sys/class/power_supply/ucsi-source-psy-1/online": "1\n",
            "/sys/class/power_supply/BAT1/type": "Battery\n",
        }
        names = ["BAT1", "AC", "ucsi-source-psy-1"]
        self.assertIs(rb.power_online(fake_reader(files), lambda _: names), True)
        self.assertIs(rb.power_online(fake_reader(files), lambda _: ["AC", "BAT1"]), False)

    def test_power_online_unknown_without_mains_supply(self) -> None:
        self.assertEqual(rb.power_online(fake_reader({}), lambda _: ["AC1"]), rb.UNKNOWN)  # không đọc được type
        self.assertEqual(rb.power_online(fake_reader({}), lambda _: []), rb.UNKNOWN)

        def boom(_: str) -> list[str]:
            raise OSError

        self.assertEqual(rb.power_online(fake_reader({}), boom), rb.UNKNOWN)

    def test_conditions_mark_unset_tray_env(self) -> None:
        got = rb.conditions({"XT_CPU_SHARE": "off"}, fake_reader({}))
        self.assertEqual(got["tray_env"]["XT_CPU_SHARE"], "off")
        self.assertEqual(got["tray_env"]["XT_JOBS"], "unset")
        self.assertEqual(got["power_online"], rb.UNKNOWN)

    def test_manifest_records_conditions(self) -> None:
        manifest = rb.build_manifest("t", [sys.executable, "-c", "pass"], 1, fake_reader({}))
        self.assertEqual(set(manifest["conditions"]), {"tray_env", "power_online"})


def stat_line(pid: int, comm: str, ppid: int, rss_pages: int) -> str:
    """Dòng /proc/<pid>/stat đủ trường: sau `)` là state, ppid, 19 số 0 rồi RSS ở chỉ số 21."""
    return f"{pid} ({comm}) S {ppid} " + " ".join(["0"] * 19) + f" {rss_pages} 0 0\n"


class TreeTests(unittest.TestCase):
    def test_proc_table_parses_comm_with_spaces_and_parens(self) -> None:
        read = fake_reader(
            {"/proc/10/stat": stat_line(10, "a b) c", 1, 7), "/proc/11/stat": stat_line(11, "py", 10, 9)}
        )
        rows = rb.proc_table(read, lambda _: ["10", "self", "11", "12", "13"])
        self.assertEqual(rows, {10: (1, "a b) c", 7), 11: (10, "py", 9)})

    def test_proc_table_skips_malformed_and_survives_listing_error(self) -> None:
        read = fake_reader({"/proc/5/stat": "5 (x) S 1\n", "/proc/6/stat": "6 (y) S notnum " + "0 " * 30})
        self.assertEqual(rb.proc_table(read, lambda _: ["5", "6"]), {})

        def boom(_: str) -> list[str]:
            raise OSError

        self.assertEqual(rb.proc_table(read, boom), {})

    def test_tree_snapshot_sums_descendants_and_labels_direct_children(self) -> None:
        rows = {
            10: (1, "sh", 100),
            11: (10, "python", 200),
            12: (10, "ruff", 300),
            13: (11, "x", 50),
            99: (1, "o", 999),
        }
        procs, rss, label = rb.tree_snapshot(rows, 10) or (0, 0.0, "")
        self.assertEqual((procs, label), (4, "python,ruff"))
        self.assertAlmostEqual(rss, 650 * rb.PAGE_BYTES / 1048576)

    def test_tree_snapshot_edge_cases(self) -> None:
        self.assertIsNone(rb.tree_snapshot({}, 10))
        self.assertEqual((rb.tree_snapshot({10: (1, "sh", 1)}, 10) or (0, 0.0, ""))[2], "-")
        cyc = rb.tree_snapshot({1: (2, "a", 1), 2: (1, "b", 1)}, 1)  # pid tái dùng tạo vòng: không treo
        self.assertEqual((cyc or (0,))[0], 2)

    def test_watch_collects_points_until_exit(self) -> None:
        proc = mock.Mock(pid=5)
        proc.wait.side_effect = [subprocess.TimeoutExpired("x", 1), subprocess.TimeoutExpired("x", 1), None]
        tables = [{5: (1, "sh", 10)}, {}]  # lần chụp thứ hai: gốc đã biến mất, bỏ điểm
        with (
            mock.patch.object(rb, "proc_table", side_effect=tables),
            mock.patch.object(time, "monotonic", return_value=12.0),
        ):
            points = rb.watch(proc, 10.0, 1.0, fake_reader({}), lambda _: [])
        self.assertEqual([p[:2] for p in points], [(2.0, 1)])

    def test_phases_merge_consecutive_labels(self) -> None:
        pts: list[rb.Point] = [(1.0, 2, 5.0, "a"), (2.0, 2, 6.0, "a"), (3.0, 3, 9.0, "b")]
        self.assertEqual(
            rb.phases_of(pts),
            [{"label": "a", "start_s": 1.0, "end_s": 2.0}, {"label": "b", "start_s": 3.0, "end_s": 3.0}],
        )

    def test_metrics_unknown_without_points_and_peaks_with(self) -> None:
        self.assertEqual(
            rb.tree_metrics([]), {"peak_tree_rss_mib": rb.UNKNOWN, "peak_procs": rb.UNKNOWN, "phases": rb.UNKNOWN}
        )
        got = rb.tree_metrics([(1.0, 2, 5.04, "a"), (2.0, 7, 9.26, "b")])
        self.assertEqual((got["peak_tree_rss_mib"], got["peak_procs"]), (9.3, 7))

    def test_real_run_samples_tree_and_manifest_records_scope(self) -> None:
        manifest = rb.build_manifest("t", [sys.executable, "-c", "import time; time.sleep(0.5)"], 1, interval=0.05)
        sample = manifest["samples"][0]
        self.assertIsInstance(sample["peak_tree_rss_mib"], float)
        self.assertGreaterEqual(sample["peak_procs"], 1)
        self.assertIsInstance(sample["phases"], list)
        self.assertEqual(manifest["peak_tree_scope"], "process_tree_sampled")
        self.assertEqual(manifest["sampling_interval_s"], 0.05)
        self.assertEqual(rb.validate_manifest(manifest), [])

    def test_main_rejects_bad_interval(self) -> None:
        for bad in ("0", "0.01", "-1", "nan", "inf"):
            with self.subTest(interval=bad), self.assertRaises(SystemExit), mock.patch.object(sys, "stderr"):
                rb.main(["--label", "x", "--interval", bad, "--out", "/dev/null", "--", "true"])

    def test_read_text_replaces_invalid_utf8_and_proc_table_keeps_the_branch(self) -> None:
        # comm bị kernel cắt giữa ký tự nhiều byte: không được làm mất cả tiến trình (và các con của nó)
        comm = "bộ-kiểm-thử".encode()[:15]
        with tempfile.TemporaryDirectory() as tmp:
            stat = Path(tmp) / "stat"
            stat.write_bytes(b"11 (" + comm + b") S 10 " + b" ".join([b"0"] * 19) + b" 90000 0 0\n")
            text = rb.read_text(str(stat))
        self.assertIn(chr(0xFFFD), text)
        rows = rb.proc_table(
            fake_reader({"/proc/11/stat": text, "/proc/10/stat": stat_line(10, "bash", 1, 1)}), lambda _: ["10", "11"]
        )
        self.assertEqual(rows[11][0], 10)
        self.assertEqual(rows[11][2], 90000)
        self.assertEqual((rb.tree_snapshot(rows, 10) or (0,))[0], 2)

    def test_interrupt_kills_the_measured_command(self) -> None:
        seen: list[subprocess.Popen[bytes]] = []

        def boom(proc: subprocess.Popen[bytes], *_: object) -> list[rb.Point]:
            seen.append(proc)
            raise KeyboardInterrupt

        with mock.patch.object(rb, "watch", side_effect=boom), self.assertRaises(KeyboardInterrupt):
            rb.run_sample([sys.executable, "-c", "import time; time.sleep(60)"], 1.0, fake_reader({}))
        seen[0].wait(timeout=10)
        self.assertIsNotNone(seen[0].returncode)
        self.assertNotEqual(seen[0].returncode, 0)  # bị kill, không chờ đủ 60 giây

    def test_interrupt_kills_grandchildren_too(self) -> None:
        seen: list[subprocess.Popen[bytes]] = []

        def live_in_group(pgid: int) -> int:
            """Số tiến trình còn sống (không tính zombie chờ cha thu dọn) trong nhóm `pgid`."""
            count = 0
            for name in os.listdir("/proc"):
                try:
                    fields = (
                        Path(f"/proc/{name}/stat")
                        .read_text(encoding="utf-8", errors="replace")
                        .rpartition(")")[2]
                        .split()
                    )
                except OSError:
                    continue
                count += name.isdigit() and int(fields[2]) == pgid and fields[0] != "Z"
            return count

        def boom(proc: subprocess.Popen[bytes], *_: object) -> list[rb.Point]:
            seen.append(proc)
            poll_until(lambda: live_in_group(proc.pid) >= 2)  # bash và cháu `sleep` đều đã chạy
            raise RuntimeError("ngắt")

        def poll_until(done: Callable[[], bool]) -> None:
            end = time.monotonic() + 10
            while not done() and time.monotonic() < end:
                time.sleep(0.05)

        with mock.patch.object(rb, "watch", side_effect=boom), self.assertRaises(RuntimeError):
            rb.run_sample(["bash", "-c", "sleep 61.5 & wait"], 1.0, fake_reader({}))
        poll_until(lambda: live_in_group(seen[0].pid) == 0)
        self.assertEqual(live_in_group(seen[0].pid), 0, "cháu `sleep` còn sống sau khi bị ngắt")

    def test_kill_group_ignores_finished_command(self) -> None:
        with subprocess.Popen(["true"], start_new_session=True) as proc:
            proc.wait()
        rb.kill_group(proc)  # nhóm đã hết: không ném lỗi


class SampleTests(unittest.TestCase):
    def test_sample_has_all_keys(self) -> None:
        sample = rb.run_sample([sys.executable, "-c", "pass"], 1.0, fake_reader({}))
        self.assertEqual(
            set(sample), set(rb.SAMPLE_KEYS) | {"peak_tree_rss_mib", "peak_procs", "phases", "tool_cpu_seconds"}
        )
        self.assertGreaterEqual(sample["tool_cpu_seconds"], 0)
        self.assertEqual(sample["exit_code"], 0)
        self.assertEqual(sample["psi_delta_us"]["cpu"], rb.UNKNOWN)

    def test_failing_command_keeps_exit_code(self) -> None:
        sample = rb.run_sample([sys.executable, "-c", "raise SystemExit(3)"], 1.0, fake_reader({}))
        self.assertEqual(sample["exit_code"], 3)

    def test_utilization_unknown_when_no_grant(self) -> None:
        sample = rb.run_sample([sys.executable, "-c", "pass"], 0.0, fake_reader({}))
        self.assertEqual(sample["cpu_utilization"], rb.UNKNOWN)

    def test_utilization_from_fake_clock(self) -> None:
        times = [
            mock.Mock(user=0.0, system=0.0, children_user=0.0, children_system=0.0),
            mock.Mock(user=0.2, system=0.1, children_user=1.0, children_system=0.5),
        ]
        with (
            mock.patch.object(os, "times", side_effect=times),
            mock.patch.object(time, "monotonic", side_effect=[10.0, 13.0]),
        ):
            sample = rb.run_sample([sys.executable, "-c", "pass"], 1.0, fake_reader({}))
        self.assertEqual(sample["wall_seconds"], 3.0)
        self.assertEqual(sample["cpu_seconds"], 1.5)
        self.assertEqual(sample["cpu_utilization"], 0.5)
        self.assertEqual(sample["tool_cpu_seconds"], 0.3)  # user + system của chính công cụ


class ManifestTests(unittest.TestCase):
    def build(self) -> dict[str, Any]:
        return rb.build_manifest("t", [sys.executable, "-c", "pass"], 2, fake_reader({}))

    def test_manifest_valid_and_complete(self) -> None:
        manifest = self.build()
        self.assertEqual(rb.validate_manifest(manifest), [])
        self.assertEqual(len(manifest["samples"]), 2)
        self.assertEqual(manifest["formulas"], rb.FORMULAS)
        self.assertEqual(manifest["peak_scope"], "single_process")

    def test_validate_reports_problems(self) -> None:
        manifest = self.build()
        del manifest["sha"]
        manifest["schema"] = 99
        manifest["samples"] = [{"exit_code": None}]
        errors = rb.validate_manifest(manifest)
        self.assertIn("thiếu khoá sha", errors)
        self.assertIn("schema lạ: 99", errors)
        self.assertIn("mẫu 0 thiếu exit_code", errors)
        manifest["samples"] = [{**self.build()["samples"][0], "exit_code": 3}]
        self.assertTrue(any("thoát 3" in e for e in rb.validate_manifest(manifest)))

    def test_validate_requires_peak_scope(self) -> None:
        manifest = self.build()
        del manifest["peak_scope"]
        self.assertIn("thiếu khoá peak_scope", rb.validate_manifest(manifest))

    def test_command_argv_is_redacted(self) -> None:
        manifest = rb.build_manifest(
            "t", [sys.executable, "-c", "pass", "GH_TOKEN=ghp_FAKEexample000"], 1, fake_reader({})
        )
        self.assertNotIn("ghp_FAKEexample000", json.dumps(manifest["command"]))

    def test_flag_and_value_in_separate_argv_items_are_redacted(self) -> None:
        got = rb.redacted_command(["true", "--password", "hunter2secret", "-u", "bob:pw12345"])
        self.assertNotIn("hunter2secret", json.dumps(got))
        self.assertNotIn("pw12345", json.dumps(got))
        self.assertEqual(got[0], "true")

    def test_quoted_values_with_spaces_stay_redacted(self) -> None:
        cases = [
            ["sh", "-c", "API_KEY='abc defghi' make test"],
            ["tool", "api_key='abc defghi'"],
            ["tool", "secret: 'it\"s hiddenTail'"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                text = json.dumps(rb.redacted_command(argv))
                self.assertNotIn("defghi", text)
                self.assertNotIn("hiddenTail", text)

    def test_secret_flag_masks_whole_next_item_even_with_odd_quote(self) -> None:
        got = rb.redacted_command(["tool", "--token", "a'bcdefgh", "--api-key", "zzTopSecret", "--name", "ok"])
        self.assertNotIn("bcdefgh", json.dumps(got))
        self.assertNotIn("zzTopSecret", json.dumps(got))
        self.assertEqual(got[-2:], ["--name", "ok"])

    def test_common_secret_flag_forms_are_redacted(self) -> None:
        cases = [
            ["docker", "login", "-p", "hunter22"],
            ["sshpass", "-p", "hunter22", "ssh", "host"],
            ["cmd", "--pass", "hunter22"],
            ["cmd", "--pw", "hunter22"],
            ["cmd", "--auth", "hunter22"],
            ["cmd", "--credentials", "hunter22"],
            ["curl", "-H", "X-Api-Key: hunter22"],
            ["cmd", "x-api-key:hunter22"],
            ["curl", "-u", "bob:hunter22"],
            ["curl", "-U", "bob:hunter22"],  # `-U` = --proxy-user
            ["curl", "--USER", "bob:hunter22"],
            ["curl", "--proxy-user", "bob:hunter22"],
            ["cmd", "--key", "hunter22"],
            ["openssl", "req", "-key", "hunter22"],
            ["cmd", "--ssh-key", "hunter22"],
            ["cmd", "--pw=hunter22"],
            ["cmd", "--pwd=hunter22"],
            ["cmd", "--auth=hunter22"],
            ["cmd", "--password=hunter 22"],  # khoảng trắng trong giá trị
            ["curl", "--header=X-Api-Key: hunter22"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                self.assertNotIn("hunter22", json.dumps(rb.redacted_command(argv)))
                self.assertNotIn("22", "".join(rb.redacted_command(argv)).replace("***", ""))

    def test_harmless_argv_is_kept(self) -> None:
        for argv in (
            ["python3", "-u", "scripts/x.py"],
            ["python3", "-u", "-m", "unittest"],
            ["tool", "--sort-keys", "out.json"],
            ["ssh", "-p", "22", "host"],
            ["docker", "run", "-p", "80:80", "img"],
            ["docker", "run", "-p", "127.0.0.1:8080:80", "img"],
            ["cmd", "--passthrough", "yes"],
            ["python3", "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
            ["pytest", "-p", "no:cacheprovider"],
            ["mkdir", "-p", "build/out"],
            ["git", "log", "-p", "HEAD"],
            ["git", "commit", "--author", "Bob <b@x>"],
            ["cmd", "--key-file", "k.pem"],
            ["cmd", "compass: north"],
            ["cmd", "--author=Bob"],
        ):
            with self.subTest(argv=argv):
                self.assertEqual(rb.redacted_command(argv), argv)

    def test_unsplittable_redaction_keeps_argv_structure(self) -> None:
        with mock.patch.object(xt, "redact", side_effect=lambda text: text.replace("S3CRET", "***")):
            # lượt nối trả chuỗi nháy lẻ → không tách được → trả danh sách đã che từng phần tử, không gộp
            with mock.patch.object(shlex, "split", side_effect=ValueError):
                self.assertEqual(rb.redacted_command(["tool", "k=S3CRET"]), ["tool", "k=***"])

    def test_committed_manifests_are_valid(self) -> None:
        for path in sorted((ROOT / "research/data/resource-baseline").glob("*.json")):
            with self.subTest(path.name):
                self.assertEqual(rb.validate_manifest(json.loads(path.read_text(encoding="utf-8"))), [])

    def test_validate_empty_samples(self) -> None:
        self.assertIn("samples rỗng", rb.validate_manifest({"schema": rb.SCHEMA, "samples": []}))


class CliTests(unittest.TestCase):
    def test_main_writes_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sub" / "m.json"
            code = rb.main(["--label", "x", "--repeat", "1", "--out", str(out), "--", sys.executable, "-c", "pass"])
            data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(data["label"], "x")

    def test_main_rejects_empty_command(self) -> None:
        with self.assertRaises(SystemExit), mock.patch.object(sys, "stderr"):
            rb.main(["--label", "x", "--out", "/dev/null"])

    def test_main_reports_invalid_manifest(self) -> None:
        bad = {"schema": rb.SCHEMA, "samples": []}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rb, "build_manifest", return_value=bad):
            out = Path(tmp) / "m.json"
            with mock.patch.object(sys, "stderr"):
                code = rb.main(["--label", "x", "--out", str(out), "cmd"])
            self.assertFalse(out.exists())
            self.assertTrue(out.with_name("m.json.invalid").exists())
        self.assertEqual(code, 1)

    def test_failing_command_keeps_samples_only_as_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "m.json"
            with mock.patch.object(sys, "stderr"):
                code = rb.main(
                    [
                        "--label",
                        "x",
                        "--repeat",
                        "1",
                        "--out",
                        str(out),
                        "--",
                        sys.executable,
                        "-c",
                        "raise SystemExit(3)",
                    ]
                )
            self.assertEqual(code, 1)
            self.assertFalse(out.exists())
            invalid = json.loads(out.with_name("m.json.invalid").read_text(encoding="utf-8"))
            self.assertEqual(invalid["samples"][0]["exit_code"], 3)

    def test_script_runs_under_isolated_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "m.json"
            script = str(ROOT / "scripts" / "xt_resource_baseline.py")
            cmd = [
                sys.executable,
                "-I",
                script,
                "--label",
                "i",
                "--repeat",
                "1",
                "--out",
                str(out),
                "--",
                sys.executable,
                "-c",
                "pass",
            ]
            done = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(out.exists())

    def test_script_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "m.json"
            argv = ["x", "--label", "e", "--repeat", "1", "--out", str(out), "--", sys.executable, "-c", "pass"]
            with mock.patch.object(sys, "argv", argv), self.assertRaises(SystemExit) as ctx:
                runpy.run_path(str(ROOT / "scripts" / "xt_resource_baseline.py"), run_name="__main__")
            self.assertTrue(out.exists())
        self.assertEqual(ctx.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
