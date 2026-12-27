import logging
import sys
from pathlib import Path

from tqdm import tqdm

from pyscraper.utils import URLComparisonMixin, safe_file_name_from_url

logger = logging.getLogger("pyscraper.webfile")


class MyTqdm(tqdm):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("file", sys.stderr)
        if "disable" not in kwargs:
            if hasattr(kwargs["file"], "isatty") and not kwargs["file"].isatty():
                kwargs["disable"] = True
            elif logger.getEffectiveLevel() > logging.INFO:
                kwargs["disable"] = True
            else:
                kwargs["disable"] = False

        super().__init__(*args, **kwargs)


class FileIOBase:
    def __init__(self):
        self.logger = logging.getLogger(".".join([__name__, self.__class__.__name__]))
        self.position = 0

    def seek(self, position: int) -> int:
        """Move the file pointer to a new position."""
        self.position = position
        return position

    def tell(self) -> int:
        """Return the current file pointer position."""
        return self.position


class WebFileMixin(URLComparisonMixin):
    def get_file_name(self):
        return safe_file_name_from_url(self.url, "download")

    def _apply_naming(self, directory, file_name, file_stem, file_suffix):
        self.directory = directory
        self.file_name = file_name
        self.file_stem = file_stem
        self.file_suffix = file_suffix

    @property
    def directory(self):
        if not getattr(self, "_directory", None):
            self._directory = Path(".")
        return self._directory

    @directory.setter
    def directory(self, directory):
        if directory:
            if isinstance(directory, Path):
                self._directory = directory
            elif isinstance(directory, str):
                self._directory = Path(directory)

    @property
    def file_stem(self):
        if file_name := getattr(self, "_file_name", None):
            return Path(file_name).stem
        if file_stem := getattr(self, "_file_stem", None):
            return file_stem
        return Path(self.get_file_name()).stem

    @file_stem.setter
    def file_stem(self, file_stem):
        if file_stem:
            self._file_stem = file_stem

    @property
    def file_suffix(self):
        if file_name := getattr(self, "_file_name", None):
            return Path(file_name).suffix
        if file_suffix := getattr(self, "_file_suffix", None):
            return file_suffix
        return Path(self.get_file_name()).suffix

    @file_suffix.setter
    def file_suffix(self, file_suffix):
        if file_suffix:
            self._file_suffix = file_suffix

    @property
    def file_name(self):
        if file_name := getattr(self, "_file_name", None):
            return file_name
        else:
            return self.file_stem + self.file_suffix

    @file_name.setter
    def file_name(self, file_name):
        if file_name:
            self._file_name = file_name

    @property
    def file_path(self):
        return Path(self.directory, self.file_name)

    def unlink(self):
        try:
            self.file_path.unlink()
        except FileNotFoundError:
            pass
