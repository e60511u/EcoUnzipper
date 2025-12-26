"""
ZIP handler with progressive truncation.
Extracts files in reverse offset order and truncates the archive after each extraction
to reclaim disk space in real-time.
"""

import zipfile
import os
import struct
from pathlib import Path
from typing import Callable, Optional


class ZipHandler:
    """Handles ZIP extraction with progressive truncation to save disk space."""
    
    def __init__(self, archive_path: str, password: Optional[str] = None):
        self.archive_path = archive_path
        self.password = password.encode() if password else None
    
    def _get_local_header_sizes(self, offset: int) -> tuple[int, int]:
        """Read filename and extra field lengths from local file header."""
        with open(self.archive_path, 'rb') as f:
            f.seek(offset)
            sig = f.read(4)
            if sig != b'PK\x03\x04':
                raise ValueError(f"Invalid local file header at offset {offset}")
            
            f.seek(offset + 26)
            fn_len = struct.unpack('<H', f.read(2))[0]
            extra_len = struct.unpack('<H', f.read(2))[0]
        
        return fn_len, extra_len
    
    def _calculate_local_header_size(self, offset: int) -> int:
        """Calculate total size of local file header including variable fields."""
        fn_len, extra_len = self._get_local_header_sizes(offset)
        return 30 + fn_len + extra_len  # 30 bytes fixed + variable parts
    
    def _collect_entries(self) -> list[dict]:
        """
        Collect all entries from the ZIP file with their byte offsets.
        Returns entries sorted by offset in descending order (last file first).
        """
        entries = []
        
        with zipfile.ZipFile(self.archive_path, 'r') as zf:
            for info in zf.infolist():
                try:
                    local_header_size = self._calculate_local_header_size(info.header_offset)
                except ValueError:
                    continue
                
                # Check for data descriptor (bit 3 of flag)
                has_data_descriptor = bool(info.flag_bits & 0x08)
                data_descriptor_size = 0
                if has_data_descriptor:
                    # ZIP64 uses 24 bytes, normal uses 16 bytes
                    if info.file_size >= 0xFFFFFFFF or info.compress_size >= 0xFFFFFFFF:
                        data_descriptor_size = 24
                    else:
                        data_descriptor_size = 16
                
                entries.append({
                    'filename': info.filename,
                    'header_offset': info.header_offset,
                    'is_dir': info.is_dir(),
                    'local_header_size': local_header_size,
                    'compress_size': info.compress_size,
                    'file_size': info.file_size,
                    'data_descriptor_size': data_descriptor_size,
                    'is_encrypted': bool(info.flag_bits & 0x01),
                })
        
        # Sort by offset descending (last file first for progressive truncation)
        entries.sort(key=lambda e: e['header_offset'], reverse=True)
        
        return entries
    
    def get_total_size(self) -> int:
        """Get total uncompressed size of all files in archive."""
        with zipfile.ZipFile(self.archive_path, 'r') as zf:
            return sum(info.file_size for info in zf.infolist() if not info.is_dir())
    
    def get_archive_size(self) -> int:
        """Get current archive file size."""
        return os.path.getsize(self.archive_path)
    
    def get_file_count(self) -> int:
        """Get number of files (not directories) in archive."""
        with zipfile.ZipFile(self.archive_path, 'r') as zf:
            return sum(1 for info in zf.infolist() if not info.is_dir())
    
    def extract_progressive(
        self,
        dest_dir: str,
        progress_callback: Optional[Callable[[str, int, int], None]] = None
    ) -> tuple[int, int]:
        """
        Extract ZIP with progressive truncation to save disk space.
        
        Files are extracted in reverse offset order (last file first).
        After each file is extracted, the archive is truncated to reclaim space.
        
        Args:
            dest_dir: Destination directory for extracted files
            progress_callback: Optional callback(filename, bytes_remaining, files_remaining)
        
        Returns:
            Tuple of (files_extracted, bytes_saved)
        """
        dest = Path(dest_dir)
        dest.mkdir(parents=True, exist_ok=True)
        
        entries = self._collect_entries()
        total_files = len([e for e in entries if not e['is_dir']])
        files_extracted = 0
        initial_size = self.get_archive_size()
        
        # Check if any files are encrypted and we don't have password
        encrypted_files = [e for e in entries if e['is_encrypted']]
        if encrypted_files and not self.password:
            raise ValueError("Archive contains encrypted files but no password provided")
        
        for entry in entries:
            filename = entry['filename']
            truncate_to = entry['header_offset']
            
            if entry['is_dir']:
                # Create directory
                dir_path = dest / filename
                dir_path.mkdir(parents=True, exist_ok=True)
            else:
                # Extract file - must open fresh ZipFile each time
                # because previous truncations invalidate the Central Directory
                try:
                    with zipfile.ZipFile(self.archive_path, 'r') as zf:
                        if self.password:
                            zf.setpassword(self.password)
                        
                        # Ensure parent directory exists
                        file_path = dest / filename
                        file_path.parent.mkdir(parents=True, exist_ok=True)
                        
                        # Extract using streaming to minimize memory usage
                        info = zf.getinfo(filename)
                        with zf.open(info, pwd=self.password) as src:
                            with open(file_path, 'wb') as dst:
                                while chunk := src.read(65536):  # 64KB chunks
                                    dst.write(chunk)
                        
                        files_extracted += 1
                        
                except (zipfile.BadZipFile, KeyError) as e:
                    # Archive may already be partially truncated
                    print(f"Warning: Could not extract {filename}: {e}")
                    continue
            
            # Truncate archive to remove the extracted entry
            os.truncate(self.archive_path, truncate_to)
            
            if progress_callback:
                remaining_files = total_files - files_extracted
                progress_callback(filename, truncate_to, remaining_files)
        
        # Remove empty archive file
        if os.path.exists(self.archive_path):
            remaining = os.path.getsize(self.archive_path)
            if remaining == 0:
                os.remove(self.archive_path)
        
        bytes_saved = initial_size
        return files_extracted, bytes_saved
    
    def verify_archive(self) -> bool:
        """Verify archive integrity before extraction."""
        try:
            with zipfile.ZipFile(self.archive_path, 'r') as zf:
                if self.password:
                    zf.setpassword(self.password)
                # Test CRC of all files
                bad_file = zf.testzip()
                return bad_file is None
        except zipfile.BadZipFile:
            return False


if __name__ == '__main__':
    # Test usage
    import sys
    
    if len(sys.argv) < 3:
        print("Usage: python zip_handler.py <archive.zip> <output_dir> [password]")
        sys.exit(1)
    
    archive = sys.argv[1]
    output = sys.argv[2]
    pwd = sys.argv[3] if len(sys.argv) > 3 else None
    
    handler = ZipHandler(archive, pwd)
    
    def on_progress(filename, remaining, files_left):
        print(f"Extracted: {filename} | Archive: {remaining:,} bytes | Files left: {files_left}")
    
    files, saved = handler.extract_progressive(output, on_progress)
    print(f"\nDone! Extracted {files} files, saved {saved:,} bytes of disk space")
