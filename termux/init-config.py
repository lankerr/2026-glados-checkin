"""Prepare the private config used by run-ledger.sh; no account or network needed."""
import os
import stat
import sys
from pathlib import Path

TEMPLATE = """# 只在自己的 Termux 私有目录中编辑此文件。此文件以 shell 语法读取。
# 在引号内填写完整 Cookie。可选：另起一行设置 GLADOS_USER_AGENT。
GLADOS_COOKIE=''
"""


def config_path():
    override = os.environ.get("GLADOS_TERMUX_ENV")
    if override:
        return Path(override)
    directory = os.environ.get("GLADOS_TERMUX_CONFIG")
    return (Path(directory) if directory else Path.home() / ".config/glados-termux") / "env"


def main():
    path = config_path()
    if os.name != "posix":
        print("请在 Termux 私有目录中运行此命令。", file=sys.stderr)
        return 2
    try:
        # Set before mkdir(parents=True) so newly created ancestors are private too.
        old_mask = os.umask(0o077)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                info = path.lstat()  # Never follow links or open a FIFO to inspect it.
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                    print("配置路径不是本人的普通文件；已停止。", file=sys.stderr)
                    return 2
                if info.st_mode & 0o077:
                    print("现有文件权限过宽；内容未改动。请检查路径并设为 600。", file=sys.stderr)
                    return 2
                print(f"配置已存在，保留原内容：{path}")
                return 0
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as output:
                output.write(TEMPLATE)
        finally:
            os.umask(old_mask)
    except OSError as error:
        print(f"无法准备配置文件（{type(error).__name__}）；请检查私有路径和权限。", file=sys.stderr)
        return 2
    print(f"已创建配置模板：{path}。请编辑后再运行流水核对。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
