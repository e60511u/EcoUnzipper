"""
RAR handler with bundled UnRAR support.
Uses the bundled unrar.exe for extraction, then deletes the archive.
Progressive truncation is not possible for RAR due to solid compression.
"""

import os
import platform
from pathlib import Path
from typing import Callable, Optional

try:
    import rarfile
except ImportError:
    rarfile = None


class RarHandler:
    """Handles RAR extraction with bundled UnRAR binary."""
    
    def __init__(self, archive_path: str, password: Optional[str] = None):
        if rarfile is None:
            raise ImportError("rarfile module not installed. Run: pip install rarfile")
        
        self.archive_path = archive_path
        self.password = password
        
        # Configure rarfile to use bundled UnRAR
        self._setup_unrar_tool()
    
    def _setup_unrar_tool(self):
        """Configure rarfile to use the bundled UnRAR executable."""
        # Get the directory where this module is located
        module_dir = Path(__file__).parent.parent
        
        # Only Windows is supported with bundled binary
        if platform.system().lower() == 'windows':
            unrar_path = module_dir / 'bin' / 'windows' / 'unrar.exe'
            
            if unrar_path.is_file():
                rarfile.UNRAR_TOOL = str(unrar_path)
            else:
                # Fall back to system PATH
                # User needs to have unrar.exe in PATH or download it
                pass
        
        # Force tool setup to use our configuration
        try:
            rarfile.tool_setup(force=True)
        except rarfile.RarCannotExec:
            raise RuntimeError(
                "UnRAR executable not found!\n"
                "Please download unrar.exe from https://www.rarlab.com/rar_add.htm\n"
                "and place it in: bin/windows/unrar.exe\n"
                "Or install it system-wide and add to PATH."
            )
    
    def get_total_size(self) -> int:
        """Get total uncompressed size of all files in archive."""
        with rarfile.RarFile(self.archive_path, 'r') as rf:
            return sum(info.file_size for info in rf.infolist() if not info.is_dir())
    
    def get_archive_size(self) -> int:
        """Get current archive file size."""
        return os.path.getsize(self.archive_path)
    
    def get_file_count(self) -> int:
        """Get number of files (not directories) in archive."""
        with rarfile.RarFile(self.archive_path, 'r') as rf:
            return sum(1 for info in rf.infolist() if not info.is_dir())
    
    def is_encrypted(self) -> bool:
        """Check if archive or files are encrypted."""
        with rarfile.RarFile(self.archive_path, 'r') as rf:
            # Check archive-level encryption
            if rf.needs_password():
                return True
            # Check file-level encryption
            for info in rf.infolist():
                if info.needs_password():
                    return True
        return False
    
    def extract(
        self,
        dest_dir: str,
        progress_callback: Optional[Callable[[str, int, int], None]] = None
    ) -> tuple[int, int]:
        """
        Extract RAR archive and delete after completion.
        
        Note: Progressive truncation is not possible for RAR archives
        due to solid compression where files share dictionary data.
        
        Args:
            dest_dir: Destination directory for extracted files
            progress_callback: Optional callback(filename, bytes_extracted, files_remaining)
        
        Returns:
            Tuple of (files_extracted, bytes_saved)
        """
        dest = Path(dest_dir)
        dest.mkdir(parents=True, exist_ok=True)
        
        initial_size = self.get_archive_size()
        files_extracted = 0
        bytes_extracted = 0
        
        with rarfile.RarFile(self.archive_path, 'r') as rf:
            if self.password:
                rf.setpassword(self.password)
            
            entries = [info for info in rf.infolist() if not info.is_dir()]
            total_files = len(entries)
            
            # Check encryption
            if rf.needs_password() and not self.password:
                raise ValueError("Archive is password protected but no password provided")
            
            for info in rf.infolist():
                if info.is_dir():
                    # Create directory
                    dir_path = dest / info.filename
                    dir_path.mkdir(parents=True, exist_ok=True)
                else:
                    # Extract file
                    file_path = dest / info.filename
                    file_path.parent.mkdir(parents=True, exist_ok=True)
                    
                    # Stream extraction
                    with rf.open(info) as src:
                        with open(file_path, 'wb') as dst:
                            while chunk := src.read(65536):
                                dst.write(chunk)
                    
                    files_extracted += 1
                    bytes_extracted += info.file_size
                    
                    if progress_callback:
                        remaining = total_files - files_extracted
                        progress_callback(info.filename, bytes_extracted, remaining)
        
        # Delete archive after successful extraction
        os.remove(self.archive_path)
        
        return files_extracted, initial_size
    
    def verify_archive(self) -> bool:
        """Verify archive integrity."""
        try:
            with rarfile.RarFile(self.archive_path, 'r') as rf:
                if self.password:
                    rf.setpassword(self.password)
                rf.testrar()
                return True
        except rarfile.BadRarFile:
            return False
        except rarfile.RarCRCError:
            return False


if __name__ == '__main__':
    import sys
    
    if len(sys.argv) < 3:
        print("Usage: python rar_handler.py <archive.rar> <output_dir> [password]")
        sys.exit(1)
    
    archive = sys.argv[1]
    output = sys.argv[2]
    pwd = sys.argv[3] if len(sys.argv) > 3 else None
    
    handler = RarHandler(archive, pwd)
    
    def on_progress(filename, extracted, files_left):
        print(f"Extracted: {filename} | Bytes: {extracted:,} | Files left: {files_left}")
    
    files, saved = handler.extract(output, on_progress)
    print(f"\nDone! Extracted {files} files, freed {saved:,} bytes of disk space")
