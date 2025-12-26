# Space-Saving Archive Extractor

A CLI tool that extracts `.zip`, `.rar`, and `.7z` archives while **minimizing disk space usage** by dynamically removing archive data during extraction.

## Features

- **Progressive ZIP Truncation**: Extracts files in reverse offset order and truncates the archive after each file, reclaiming disk space in real-time
- **RAR & 7z Support**: Extracts and deletes archive after completion (solid compression prevents progressive deletion)
- **Password Protection**: Supports encrypted archives with `--password` argument
- **Progress Display**: Real-time progress bars showing extraction status and space freed
- **Bundled UnRAR**: Includes support for bundled UnRAR binary (Windows)

## Installation

1. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. **For RAR support**: Download `unrar.exe` from [rarlab.com](https://www.rarlab.com/rar_add.htm) and place it in `bin/windows/unrar.exe`

## Usage

```bash
# Basic extraction (deletes archive after)
python extractor.py archive.zip

# Extract to specific directory
python extractor.py archive.rar -o ./extracted

# Extract password-protected archive
python extractor.py encrypted.7z --password mysecret

# Keep archive after extraction (no deletion)
python extractor.py archive.zip --keep

# Verify archive integrity before extracting
python extractor.py archive.zip --verify

# Quiet mode (no progress bars)
python extractor.py archive.zip -q
```

## Command Line Arguments

| Argument | Description |
|----------|-------------|
| `archive` | Path to the archive file (.zip, .rar, or .7z) |
| `-o, --output` | Output directory (default: same as archive location) |
| `-p, --password` | Password for encrypted archives |
| `-k, --keep` | Keep the archive file after extraction |
| `-v, --verify` | Verify archive integrity before extracting |
| `-q, --quiet` | Suppress progress output |

## How It Works

### ZIP Files (Progressive Truncation)
1. Reads the Central Directory to get file offsets
2. Sorts files by offset in **descending order** (last file first)
3. Extracts each file and immediately truncates the archive
4. This reclaims disk space as extraction progresses

### RAR & 7z Files
These formats use solid compression where files share dictionary data, making progressive truncation impossible. The tool:
1. Extracts all files normally
2. Deletes the archive after successful extraction

## Project Structure

```
Project1/
├── extractor.py           # Main CLI entry point
├── requirements.txt       # Python dependencies
├── README.md             # This file
├── handlers/
│   ├── __init__.py
│   ├── zip_handler.py    # ZIP with progressive truncation
│   ├── rar_handler.py    # RAR with bundled unrar
│   └── sevenz_handler.py # 7z using py7zr
└── bin/
    └── windows/
        └── unrar.exe     # Download from rarlab.com
```

## Requirements

- Python 3.10+
- py7zr >= 0.20.0
- rarfile >= 4.1
- tqdm >= 4.65.0 (optional, for progress bars)
- unrar.exe (for RAR support, download separately)

## License

UnRAR is free to use and distribute. See [rarlab.com](https://www.rarlab.com/license.htm) for details.
