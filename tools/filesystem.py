"""Safe Windows FileSystemController and Explorer integration."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re
import shutil
import subprocess

import win32gui

from config.settings import ROOT
from tools.registry import Refused

PROTECTED_PARTS = {
    "windows",
    "system32",
    "syswow64",
    "program files",
    "program files (x86)",
    "programdata",
}


def standard_folders() -> dict[str, Path]:
    home = Path.home()
    return {
        "desktop": home / "Desktop",
        "documents": home / "Documents",
        "downloads": home / "Downloads",
        "pictures": home / "Pictures",
        "music": home / "Music",
        "videos": home / "Videos",
        "home": home,
        "jarvis": ROOT,
        "project": ROOT,
    }


def _is_protected(path: Path) -> bool:
    resolved = path.resolve()
    if len(resolved.parts) <= 2:
        return True
    return any(part.lower() in PROTECTED_PARTS for part in resolved.parts[:4])


def explorer_context(target_hwnd: int = 0) -> dict:
    """Inspect active/target Windows Explorer window path and selection via Shell COM."""
    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        shell = Dispatch("Shell.Application")
        chosen = None
        for win in shell.Windows():
            try:
                hwnd = int(win.HWND)
                if target_hwnd and hwnd == target_hwnd:
                    chosen = win
                    break
                if chosen is None and hwnd == win32gui.GetForegroundWindow():
                    chosen = win
            except Exception:
                continue
        if chosen is None:
            return {}
        doc = chosen.Document
        folder_path = Path(doc.Folder.Self.Path)
        selected = [Path(item.Path) for item in doc.SelectedItems()]
        visible = []
        for idx, item in enumerate(doc.Folder.Items()):
            if idx >= 40:
                break
            try:
                visible.append(Path(item.Path))
            except Exception:
                continue
        return {
            "hwnd": int(chosen.HWND),
            "path": folder_path,
            "selected": selected,
            "visible": visible,
            "window": chosen,
        }
    except Exception:
        return {}
    finally:
        pythoncom.CoUninitialize()


class FileSystemController:
    def __init__(self, roots: list[Path] | None = None):
        home = Path.home()
        self.roots = roots or [
            home / "Desktop",
            home / "Documents",
            home / "Downloads",
            ROOT.parent,
            ROOT,
        ]
        self.history: list[Path] = []
        self.last_folder: Path | None = None
        self.last_file: Path | None = None

    def _record_folder(self, folder: Path) -> None:
        if self.last_folder and self.last_folder != folder:
            self.history.append(self.last_folder)
            if len(self.history) > 20:
                self.history.pop(0)
        self.last_folder = folder

    def resolve_folder(self, query: str, target_hwnd: int = 0) -> Path:
        clean = re.sub(r"^(?:my|the)\s+", "", query.strip(), flags=re.IGNORECASE).strip(" \"'")
        clean = re.sub(r"\s+folder$", "", clean, flags=re.IGNORECASE).strip()
        low = clean.lower()
        if not low or low in {"folder", "a folder", "directory", "this folder"}:
            ctx = explorer_context(target_hwnd)
            if ctx.get("selected"):
                dirs = [p for p in ctx["selected"] if p.is_dir()]
                if len(dirs) == 1:
                    return dirs[0]
            if self.last_folder and self.last_folder.is_dir():
                return self.last_folder
            raise Refused("Which folder would you like me to open?")
        if low in {"parent", "parent folder", "up"}:
            ctx = explorer_context(target_hwnd)
            base = ctx.get("path") or self.last_folder or (self.last_file.parent if self.last_file else None)
            if not base:
                raise Refused("Which folder's parent should I open?")
            return base.parent
        if low in {"containing", "containing folder", "file folder"} and self.last_file:
            return self.last_file.parent
        std = standard_folders()
        if low in std and std[low].is_dir():
            return std[low]
        parts = [p for p in re.split(r"[\\/]+", clean) if p]
        if len(parts) >= 2 and parts[0].lower() in std:
            anchored = std[parts[0].lower()].joinpath(*parts[1:])
            if anchored.is_dir():
                return anchored.resolve()
        direct = Path(clean).expanduser()
        if direct.is_absolute() and direct.is_dir():
            return direct.resolve()
        # Search known roots up to depth 2
        tokens = [t for t in re.split(r"[\s_-]+", low) if t]
        matches: list[Path] = []
        seen: set[Path] = set()
        for root in self.roots:
            if not root.is_dir():
                continue
            candidates = [root] + [p for p in root.iterdir() if p.is_dir()]
            for d in list(candidates):
                try:
                    candidates.extend(c for c in d.iterdir() if c.is_dir())
                except OSError:
                    continue
            for p in candidates:
                resolved = p.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                name_low = resolved.name.lower()
                if name_low == low or all(t in name_low for t in tokens):
                    matches.append(resolved)
        exact = [m for m in matches if m.name.lower() == low]
        if len(exact) == 1:
            return exact[0]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            choices = ", ".join(str(m) for m in matches[:4])
            raise Refused(f"Multiple folders match '{clean}': {choices}. Which one?")
        raise Refused(f"I couldn't find a folder matching '{clean}'.")

    def resolve_path(self, query: str, target_hwnd: int = 0) -> Path:
        clean = query.strip().strip("\"'")
        low = clean.lower()
        if low in {"this", "this file", "that", "it", "selected"}:
            ctx = explorer_context(target_hwnd)
            if ctx.get("selected"):
                return ctx["selected"][0]
            if self.last_file and self.last_file.exists():
                return self.last_file
            raise Refused("Select a file in Explorer or name the file first.")
        p = Path(clean).expanduser()
        if p.is_absolute() and p.exists():
            return p.resolve()
        if self.last_folder and (self.last_folder / clean).exists():
            return (self.last_folder / clean).resolve()
        matches = self.find_entries(clean, limit=6)
        if not matches:
            raise Refused(f"I couldn't find '{clean}'.")
        if len(matches) == 1:
            return matches[0]
        exact = [m for m in matches if m.name.lower() == low]
        if len(exact) == 1:
            return exact[0]
        names = ", ".join(f"{i+1}. {m.name}" for i, m in enumerate(matches[:4]))
        raise Refused(f"Multiple matches found: {names}. Specify which file.")

    def find_entries(
        self,
        query: str = "",
        folder: str = "",
        ext: str = "",
        today_only: bool = False,
        limit: int = 20,
    ) -> list[Path]:
        roots = [self.resolve_folder(folder)] if folder else [r for r in self.roots if r.is_dir()]
        tokens = [
            t
            for t in re.split(r"[\s_-]+", query.lower())
            if t and t not in {"my", "the", "a", "an", "file", "files", "newest", "latest", "today", "downloaded"}
        ]
        today = datetime.now().date()
        hits: list[Path] = []
        seen: set[Path] = set()
        for root in roots:
            if not root.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in {"node_modules", "__pycache__", ".venv"}]
                rel_depth = len(Path(dirpath).relative_to(root).parts)
                if rel_depth > 2:
                    dirnames[:] = []
                for fname in filenames:
                    p = Path(dirpath) / fname
                    if ext and p.suffix.lower() != ("." + ext.lstrip(".").lower()):
                        continue
                    if today_only and datetime.fromtimestamp(p.stat().st_mtime).date() != today:
                        continue
                    name_low = fname.lower()
                    if tokens and not all(t in name_low for t in tokens):
                        continue
                    resolved = p.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        hits.append(resolved)
        hits.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return hits[:limit]

    def list_folder(self, folder: str = "", target_hwnd: int = 0) -> str:
        target = self.resolve_folder(folder, target_hwnd) if folder else (
            explorer_context(target_hwnd).get("path") or self.last_folder or standard_folders()["downloads"]
        )
        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        if not entries:
            return f"{target.name} is empty."
        preview = [f"{p.name}/" if p.is_dir() else p.name for p in entries[:15]]
        extra = f" (+{len(entries) - 15} more)" if len(entries) > 15 else ""
        self._record_folder(target)
        return f"{target}: " + ", ".join(preview) + extra

    def open_folder(self, folder: str, target_hwnd: int = 0) -> str:
        target = self.resolve_folder(folder, target_hwnd)
        try:
            os.startfile(str(target.resolve()))
        except OSError as exc:
            raise Refused("Explorer could not open the folder. Check access and availability.") from exc
        self._record_folder(target)
        return f"Opened {target}."

    def go_back(self) -> str:
        if not self.history:
            raise Refused("There is no previous folder in this session.")
        prev = self.history.pop()
        os.startfile(prev)
        self.last_folder = prev
        return f"Opened {prev}."

    def open_item(self, query: str, target_hwnd: int = 0) -> str:
        target = self.resolve_path(query, target_hwnd)
        os.startfile(target)
        if target.is_dir():
            self._record_folder(target)
        else:
            self.last_file = target
            self._record_folder(target.parent)
        return f"Opened {target.name}."

    def create_folder(self, name: str, parent: str = "", target_hwnd: int = 0) -> str:
        clean = name.strip().strip("\"'")
        if not clean or any(c in clean for c in '<>:"/\\|?*'):
            raise Refused("Provide a valid folder name without special path characters.")
        if parent:
            base = self.resolve_folder(parent, target_hwnd)
        else:
            ctx = explorer_context(target_hwnd)
            base = ctx.get("path") or self.last_folder or standard_folders()["desktop"]
        if _is_protected(base):
            raise Refused("Creating folders in protected system directories is not allowed.")
        dest = (base / clean).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        if not dest.is_dir():
            raise Refused(f"Could not verify created folder {dest}.")
        self._record_folder(dest)
        return f"Created folder {dest.name} in {base.name}."

    def rename(self, target_query: str, new_name: str, target_hwnd: int = 0) -> str:
        clean = new_name.strip().strip("\"'")
        if not clean or any(c in clean for c in '<>:"/\\|?*'):
            raise Refused("Provide a valid new name.")
        src = self.resolve_path(target_query, target_hwnd)
        if _is_protected(src):
            raise Refused("Renaming protected system files is not allowed.")
        dest = src.with_name(clean)
        if dest.exists():
            raise Refused(f"{dest.name} already exists in {src.parent.name}.")
        src.rename(dest)
        if not dest.exists():
            raise Refused("Rename could not be verified.")
        self.last_file = dest if dest.is_file() else self.last_file
        return f"Renamed {src.name} to {dest.name}."

    def copy(self, src_query: str, dst_folder: str, ask=None, target_hwnd: int = 0) -> str:
        src = self.resolve_path(src_query, target_hwnd)
        dest_dir = self.resolve_folder(dst_folder, target_hwnd)
        if _is_protected(dest_dir):
            raise Refused("Copying into protected system directories is not allowed.")
        dest = dest_dir / src.name
        if dest.exists() and (not ask or ask(f"Overwrite existing {dest.name} in {dest_dir.name}?") != "once"):
            raise Refused("Overwrite cancelled.")
        if src.is_dir():
            shutil.copytree(src, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dest)
        if not dest.exists():
            raise Refused("Copy destination could not be verified.")
        self.last_file = dest if dest.is_file() else self.last_file
        return f"Copied {src.name} to {dest_dir.name}."

    def move(self, src_query: str, dst_folder: str, ask=None, target_hwnd: int = 0) -> str:
        src = self.resolve_path(src_query, target_hwnd)
        dest_dir = self.resolve_folder(dst_folder, target_hwnd)
        if _is_protected(src) or _is_protected(dest_dir):
            raise Refused("Moving protected system items is not allowed.")
        dest = dest_dir / src.name
        if dest.exists() and (not ask or ask(f"Overwrite existing {dest.name} in {dest_dir.name}?") != "once"):
            raise Refused("Overwrite cancelled.")
        shutil.move(str(src), str(dest))
        if not dest.exists():
            raise Refused("Move destination could not be verified.")
        self.last_file = dest if dest.is_file() else self.last_file
        self._record_folder(dest_dir)
        return f"Moved {src.name} to {dest_dir.name}."

    def delete(self, target_query: str, ask, permanent: bool = False, target_hwnd: int = 0) -> str:
        src = self.resolve_path(target_query, target_hwnd)
        if _is_protected(src):
            raise Refused("Deleting protected system files is not allowed.")
        prompt = (
            f"PERMANENTLY DELETE {src}? This cannot be undone."
            if permanent
            else f"Move {src.name} ({src.parent}) to Recycle Bin?"
        )
        if ask(prompt) != "once":
            raise Refused("Deletion cancelled.")
        if permanent:
            if src.is_dir():
                shutil.rmtree(src)
            else:
                src.unlink()
            if src.exists():
                raise Refused("Deletion could not be verified.")
            return f"Permanently deleted {src.name}."
        from win32com.shell import shell, shellcon

        res, _ = shell.SHFileOperation(
            (
                0,
                shellcon.FO_DELETE,
                str(src) + "\0",
                None,
                shellcon.FOF_ALLOWUNDO | shellcon.FOF_NOCONFIRMATION | shellcon.FOF_SILENT,
                None,
                None,
            )
        )
        if res != 0 or src.exists():
            raise Refused("Could not move item to Recycle Bin.")
        return f"Moved {src.name} to Recycle Bin."

    def properties(self, target_query: str, target_hwnd: int = 0) -> str:
        p = self.resolve_path(target_query, target_hwnd)
        st = p.stat()
        modified = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        kind = "Folder" if p.is_dir() else f"{p.suffix.lstrip('.').upper() or 'File'} ({st.st_size:,} bytes)"
        return f"{p.name} · {kind} · Modified {modified} · {p.parent}"

    def recent(self, folder: str = "", kind: str = "") -> str:
        files = self.find_entries(folder=folder, ext=kind, limit=6)
        if not files:
            return "No recent matching files found."
        self.last_file = files[0]
        return "Recent files: " + ", ".join(f"{p.name} ({p.parent.name})" for p in files)

    def reveal(self, target_query: str, target_hwnd: int = 0) -> str:
        p = self.resolve_path(target_query, target_hwnd)
        subprocess.Popen(["explorer.exe", f"/select,{p}"], shell=False)
        self.last_file = p if p.is_file() else self.last_file
        self._record_folder(p.parent)
        return f"Revealed {p.name} in Explorer."

    def explorer_sort_by_date(self, target_hwnd: int = 0) -> str:
        ctx = explorer_context(target_hwnd)
        win = ctx.get("window")
        if not win:
            raise Refused("Open a Windows Explorer window first.")
        import pythoncom

        pythoncom.CoInitialize()
        try:
            win.Document.SortColumns = "prop:-System.DateModified;"
            return "Sorted Explorer by date modified."
        except Exception as exc:
            raise Refused("Couldn't change Explorer sort order.") from exc
        finally:
            pythoncom.CoUninitialize()

    def open_newest(self, folder: str = "", ext: str = "", target_hwnd: int = 0) -> str:
        ctx = explorer_context(target_hwnd) if not folder else {}
        base = str(ctx["path"]) if ctx.get("path") else folder
        files = self.find_entries(folder=base, ext=ext, limit=1)
        if not files:
            raise Refused("No matching files found.")
        target = files[0]
        os.startfile(target)
        self.last_file = target
        self._record_folder(target.parent)
        return f"Opened newest file {target.name}."
