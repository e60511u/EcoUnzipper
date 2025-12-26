#!/usr/bin/env python3
"""
Space-Saving Archive Extractor

A CLI tool that extracts .zip, .rar, and .7z archives while minimizing disk space usage.
ZIP files use progressive truncation (extract last file first, truncate after each).
RAR and 7z files are deleted after complete extraction.

Usage:
    python extractor.py archive.zip
    python extractor.py archive.rar -o output_folder
    python extractor.py encrypted.7z --password mysecret
    python extractor.py archive.zip --keep  # Don't delete archive
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Optional

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

from handlers import ZipHandler, RarHandler, SevenZHandler


def get_handler(archive_path: str, password: Optional[str] = None):
    """Get the appropriate handler based on file extension."""
    ext = Path(archive_path).suffix.lower()
    
    if ext == '.zip':
        return ZipHandler(archive_path, password)
    elif ext == '.rar':
        return RarHandler(archive_path, password)
    elif ext == '.7z':
        return SevenZHandler(archive_path, password)
    else:
        raise ValueError(f"Unsupported archive format: {ext}")


def format_size(bytes_size: int) -> str:
    """Format bytes as human-readable size."""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if bytes_size < 1024:
            return f"{bytes_size:.1f} {unit}"
        bytes_size /= 1024
    return f"{bytes_size:.1f} PB"


def extract_with_progress(
    archive_path: str,
    output_dir: str,
    password: Optional[str] = None,
    keep_archive: bool = False,
    verify_first: bool = False
) -> tuple[int, int]:
    """
    Extract archive with progress display.
    
    Args:
        archive_path: Path to the archive file
        output_dir: Destination directory
        password: Optional password for encrypted archives
        keep_archive: If True, don't delete the archive after extraction
        verify_first: If True, verify archive integrity before extracting
    
    Returns:
        Tuple of (files_extracted, bytes_saved)
    """
    archive_path = os.path.abspath(archive_path)
    output_dir = os.path.abspath(output_dir)
    
    if not os.path.isfile(archive_path):
        raise FileNotFoundError(f"Archive not found: {archive_path}")
    
    handler = get_handler(archive_path, password)
    
    # Get archive info
    archive_size = handler.get_archive_size()
    total_size = handler.get_total_size()
    file_count = handler.get_file_count()
    
    print(f"\n{'=' * 60}")
    print(f"Archive: {os.path.basename(archive_path)}")
    print(f"Format:  {Path(archive_path).suffix.upper()[1:]}")
    print(f"Size:    {format_size(archive_size)} compressed")
    print(f"         {format_size(total_size)} uncompressed")
    print(f"Files:   {file_count}")
    print(f"Output:  {output_dir}")
    print(f"{'=' * 60}\n")
    
    # Verify if requested
    if verify_first:
        print("Verifying archive integrity...")
        if not handler.verify_archive():
            raise ValueError("Archive verification failed - file may be corrupted")
        print("Archive OK!\n")
    
    # Check available disk space
    try:
        import shutil
        free_space = shutil.disk_usage(output_dir if os.path.exists(output_dir) else os.path.dirname(output_dir)).free
        
        # For ZIP with progressive truncation, we need less space
        # For RAR/7z, we need full uncompressed size + archive size temporarily
        ext = Path(archive_path).suffix.lower()
        if ext == '.zip':
            # Progressive truncation: need roughly max(single_file_size) + some buffer
            needed = total_size // file_count * 2 if file_count > 0 else total_size
        else:
            # Need full uncompressed size (archive will be deleted at end)
            needed = total_size
        
        if free_space < needed:
            print(f"Warning: Low disk space! Available: {format_size(free_space)}, Needed: ~{format_size(needed)}")
    except (OSError, AttributeError):
        pass  # Skip check if it fails
    
    # Set up progress tracking
    if tqdm is not None:
        pbar = tqdm(
            total=file_count,
            unit='files',
            desc='Extracting',
            ncols=80
        )
        bytes_pbar = tqdm(
            total=archive_size,
            unit='B',
            unit_scale=True,
            desc='Space freed',
            ncols=80,
            bar_format='{desc}: {n_fmt}/{total_fmt} [{bar}]'
        )
    else:
        pbar = None
        bytes_pbar = None
        print("Extracting files...")
    
    def progress_callback(filename: str, remaining_or_extracted: int, files_remaining: int):
        """Called after each file is extracted."""
        if pbar is not None:
            pbar.update(1)
            pbar.set_postfix_str(os.path.basename(filename)[:30])
        
        if bytes_pbar is not None:
            # For ZIP: remaining_or_extracted is bytes remaining in archive
            # For RAR/7z: it's bytes extracted so far
            ext = Path(archive_path).suffix.lower()
            if ext == '.zip':
                bytes_freed = archive_size - remaining_or_extracted
                bytes_pbar.n = bytes_freed
            else:
                # Estimate based on files done
                bytes_freed = (file_count - files_remaining) * archive_size // file_count
                bytes_pbar.n = bytes_freed
            bytes_pbar.refresh()
        
        if pbar is None:
            print(f"  {filename}")
    
    # Extract
    ext = Path(archive_path).suffix.lower()
    
    if keep_archive:
        # Make a copy approach for keeping archive - extract normally then don't delete
        # For ZIP, we can't use progressive truncation if keeping
        if ext == '.zip':
            import zipfile
            with zipfile.ZipFile(archive_path, 'r') as zf:
                if password:
                    zf.setpassword(password.encode())
                total = len([i for i in zf.infolist() if not i.is_dir()])
                extracted = 0
                for info in zf.infolist():
                    if not info.is_dir():
                        zf.extract(info, output_dir, pwd=password.encode() if password else None)
                        extracted += 1
                        progress_callback(info.filename, archive_size, total - extracted)
            files_extracted = extracted
            bytes_saved = 0  # Didn't save any space
        elif ext == '.rar':
            import rarfile
            with rarfile.RarFile(archive_path, 'r') as rf:
                if password:
                    rf.setpassword(password)
                total = len([i for i in rf.infolist() if not i.is_dir()])
                extracted = 0
                for info in rf.infolist():
                    if not info.is_dir():
                        rf.extract(info, output_dir)
                        extracted += 1
                        progress_callback(info.filename, 0, total - extracted)
            files_extracted = extracted
            bytes_saved = 0
        else:  # .7z
            import py7zr
            with py7zr.SevenZipFile(archive_path, 'r', password=password) as szf:
                szf.extractall(output_dir)
            files_extracted = file_count
            bytes_saved = 0
            if pbar:
                pbar.update(file_count)
    else:
        # Use our space-saving handlers
        if ext == '.zip':
            files_extracted, bytes_saved = handler.extract_progressive(output_dir, progress_callback)
        else:
            files_extracted, bytes_saved = handler.extract(output_dir, progress_callback)
    
    if pbar is not None:
        pbar.close()
    if bytes_pbar is not None:
        bytes_pbar.close()
    
    return files_extracted, bytes_saved


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Space-Saving Archive Extractor - Extracts .zip, .rar, .7z while minimizing disk usage',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Examples:
  %(prog)s archive.zip                     Extract to same directory as archive
  %(prog)s archive.rar -o ./extracted      Extract to specific directory
  %(prog)s secret.7z --password mypass     Extract password-protected archive
  %(prog)s archive.zip --keep              Extract without deleting archive
  %(prog)s archive.zip --verify            Verify integrity before extracting

How it works:
  ZIP:  Progressive truncation - extracts files in reverse order, truncating
        the archive after each file to reclaim space in real-time.
  RAR:  Extracts all files, then deletes archive (solid compression prevents
        progressive deletion).
  7z:   Same as RAR - deletes after complete extraction.
        '''
    )
    
    parser.add_argument(
        'archive',
        help='Path to the archive file (.zip, .rar, or .7z)'
    )
    
    parser.add_argument(
        '-o', '--output',
        dest='output_dir',
        help='Output directory (default: same as archive location)'
    )
    
    parser.add_argument(
        '-p', '--password',
        help='Password for encrypted archives'
    )
    
    parser.add_argument(
        '-k', '--keep',
        action='store_true',
        help='Keep the archive file after extraction (don\'t delete)'
    )
    
    parser.add_argument(
        '-v', '--verify',
        action='store_true',
        help='Verify archive integrity before extracting'
    )
    
    parser.add_argument(
        '-q', '--quiet',
        action='store_true',
        help='Suppress progress output'
    )
    
    args = parser.parse_args()
    
    # Validate archive exists
    if not os.path.isfile(args.archive):
        print(f"Error: Archive not found: {args.archive}", file=sys.stderr)
        sys.exit(1)
    
    # Validate extension
    ext = Path(args.archive).suffix.lower()
    if ext not in ['.zip', '.rar', '.7z']:
        print(f"Error: Unsupported format '{ext}'. Supported: .zip, .rar, .7z", file=sys.stderr)
        sys.exit(1)
    
    # Set output directory
    if args.output_dir:
        output_dir = args.output_dir
    else:
        # Default to archive's directory
        output_dir = os.path.dirname(os.path.abspath(args.archive))
        if not output_dir:
            output_dir = '.'
    
    # Suppress tqdm if quiet
    if args.quiet:
        global tqdm
        tqdm = None
    
    try:
        files, saved = extract_with_progress(
            args.archive,
            output_dir,
            password=args.password,
            keep_archive=args.keep,
            verify_first=args.verify
        )
        
        print(f"\n✓ Successfully extracted {files} files")
        if saved > 0:
            print(f"✓ Freed {format_size(saved)} of disk space")
        
    except ValueError as e:
        print(f"\nError: {e}", file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError as e:
        print(f"\nError: {e}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n\nExtraction cancelled by user.", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        print(f"\nUnexpected error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
