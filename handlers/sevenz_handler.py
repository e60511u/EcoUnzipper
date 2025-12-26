"""
7z handler using py7zr library.
Extracts .7z archives and deletes after completion.
Progressive truncation is not possible due to solid compression.
"""

import os
from pathlib import Path
from typing import Callable, Optional

try:
    import py7zr
except ImportError:
    py7zr = None


class SevenZHandler:
    """Handles 7z extraction using pure-Python py7zr library."""
    
    def __init__(self, archive_path: str, password: Optional[str] = None):
        if py7zr is None:
            raise ImportError("py7zr module not installed. Run: pip install py7zr")
        
        self.archive_path = archive_path
        self.password = password
    
    def get_total_size(self) -> int:
        """Get total uncompressed size of all files in archive."""
        with py7zr.SevenZipFile(self.archive_path, 'r', password=self.password) as szf:
            return sum(
                entry.uncompressed for entry in szf.list()
                if not entry.is_directory
            )
    
    def get_archive_size(self) -> int:
        """Get current archive file size."""
        return os.path.getsize(self.archive_path)
    
    def get_file_count(self) -> int:
        """Get number of files (not directories) in archive."""
        with py7zr.SevenZipFile(self.archive_path, 'r', password=self.password) as szf:
            return sum(1 for entry in szf.list() if not entry.is_directory)
    
    def is_encrypted(self) -> bool:
        """Check if archive is encrypted."""
        try:
            with py7zr.SevenZipFile(self.archive_path, 'r') as szf:
                return szf.needs_password()
        except py7zr.exceptions.PasswordRequired:
            return True
    
    def extract(
        self,
        dest_dir: str,
        progress_callback: Optional[Callable[[str, int, int], None]] = None
    ) -> tuple[int, int]:
        """
        Extract 7z archive and delete after completion.
        
        Note: Progressive truncation is not possible for 7z archives
        due to solid compression (files compressed together as a block).
        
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
        
        try:
            with py7zr.SevenZipFile(self.archive_path, 'r', password=self.password) as szf:
                # Get file list
                entries = [entry for entry in szf.list() if not entry.is_directory]
                total_files = len(entries)
                
                # Check password requirement
                if szf.needs_password() and not self.password:
                    raise ValueError("Archive is password protected but no password provided")
                
                # py7zr extracts all at once - we can track via callback
                # Use extractall for best compatibility
                all_entries = szf.list()
                
                # Extract file by file for progress tracking
                for entry in all_entries:
                    if entry.is_directory:
                        dir_path = dest / entry.filename
                        dir_path.mkdir(parents=True, exist_ok=True)
                    else:
                        # Reset position and extract single file
                        szf.reset()
                        szf.extract(dest, [entry.filename])
                        
                        files_extracted += 1
                        bytes_extracted += entry.uncompressed
                        
                        if progress_callback:
                            remaining = total_files - files_extracted
                            progress_callback(entry.filename, bytes_extracted, remaining)
        
        except py7zr.exceptions.PasswordRequired:
            raise ValueError("Archive is password protected but no password provided")
        except py7zr.exceptions.Bad7zFile as e:
            raise ValueError(f"Invalid or corrupted 7z archive: {e}")
        
        # Delete archive after successful extraction
        os.remove(self.archive_path)
        
        return files_extracted, initial_size
    
    def verify_archive(self) -> bool:
        """Verify archive integrity."""
        try:
            with py7zr.SevenZipFile(self.archive_path, 'r', password=self.password) as szf:
                result = szf.test()
                return result is None or result == True
        except (py7zr.exceptions.Bad7zFile, py7zr.exceptions.CrcError):
            return False
        except py7zr.exceptions.PasswordRequired:
            return False


if __name__ == '__main__':
    import sys
    
    if len(sys.argv) < 3:
        print("Usage: python sevenz_handler.py <archive.7z> <output_dir> [password]")
        sys.exit(1)
    
    archive = sys.argv[1]
    output = sys.argv[2]
    pwd = sys.argv[3] if len(sys.argv) > 3 else None
    
    handler = SevenZHandler(archive, pwd)
    
    def on_progress(filename, extracted, files_left):
        print(f"Extracted: {filename} | Bytes: {extracted:,} | Files left: {files_left}")
    
    files, saved = handler.extract(output, on_progress)
    print(f"\nDone! Extracted {files} files, freed {saved:,} bytes of disk space")
