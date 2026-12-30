"""Identity captured before handing a path to a filesystem operation."""
from __future__ import annotations

import os
import stat
from dataclasses import dataclass


@dataclass(frozen=True)
class FileIdentity:
    device: int
    inode: int
    mode: int
    attributes: int
    size: int
    modified_ns: int
    changed_ns: int

    @classmethod
    def from_stat(cls, info: os.stat_result) -> FileIdentity:
        return cls(info.st_dev, info.st_ino, info.st_mode,
                   getattr(info, 'st_file_attributes', 0), info.st_size,
                   info.st_mtime_ns, info.st_ctime_ns)

    @property
    def is_directory(self) -> bool:
        return stat.S_ISDIR(self.mode)

    @property
    def is_normal(self) -> bool:
        return bool(self.inode and not self.attributes & 0x400
                    and (self.is_directory or stat.S_ISREG(self.mode)))

    def matches_open_file(self, opened: FileIdentity) -> bool:
        # On Windows lstat and fstat can report different ctime for the
        # same unchanged file. Compare like-for-like ctime only within
        # each API (path checks and the two handle checks).
        return (self.is_normal and not self.is_directory and opened.is_normal
                and not opened.is_directory
                and (self.device, self.inode, self.size, self.modified_ns)
                == (opened.device, opened.inode, opened.size, opened.modified_ns))

    def still_at(self, path: str) -> bool:
        try:
            return self == self.from_stat(os.lstat(path))
        except OSError:
            return False

    def same_object_at(self, path: str) -> bool:
        try:
            current = self.from_stat(os.lstat(path))
        except OSError:
            return False
        return (current.is_normal and self.is_directory == current.is_directory
                and (self.device, self.inode) == (current.device, current.inode))


@dataclass(frozen=True)
class ReplacementApproval:
    source: FileIdentity
    target: FileIdentity
    parent: FileIdentity

    def matches(self, source: str, path: str) -> bool:
        return (self.source.is_normal and not self.source.is_directory
                and self.source.still_at(source)
                and self.target.is_normal and not self.target.is_directory
                and self.parent.is_normal and self.parent.is_directory
                and self.parent.same_object_at(os.path.dirname(path))
                and self.target.still_at(path))
