# PciIdsParser.py
#
# Copyright (C) 2025 - 2026 MaxWu efipy.core@gmail.com All rights reserved.
#
# License GPL V2
#
# Description:
#   Parse pci.ids and generate:
#     1. pciids.dat : Per-vendor pickle (protocol 4) binary database
#     2. pciids.py  : Lightweight module with _VendorIndex, LazyPciIds, and PciClass
#

import os
import sys
import pickle
import argparse

_SCRIPT_DIR = os.path.dirname (os.path.abspath (__file__))
_PICKLE_PROTOCOL = 4


def find_pci_ids_file (explicit_path=None):
  """Locate pci.ids from explicit path, submodule dir, or script/current dir."""
  if explicit_path:
    if os.path.isfile (explicit_path):
      return os.path.abspath (explicit_path)
    raise FileNotFoundError (f'pci.ids not found: {explicit_path}')

  candidates = [
    os.path.join (_SCRIPT_DIR, 'pciids', 'pci.ids'),
    os.path.join ('pciids', 'pci.ids'),
    os.path.join (_SCRIPT_DIR, 'pci.ids'),
    'pci.ids',
  ]
  for path in candidates:
    if os.path.isfile (path):
      return os.path.abspath (path)

  raise FileNotFoundError (
    'Cannot locate pci.ids. Checked: ' + ', '.join (candidates)
  )


def parse_pci_ids (input_path):
  """Parse pci.ids into (PciIds, PciClass) dictionaries."""
  pci_ids = {}
  pci_class = {}

  vendor_id = None
  device_id = None
  class_code = None
  sub_class = None
  parsing_mode = None

  with open (input_path, 'r', encoding='utf-8') as fp:
    for line in fp:
      if not line or line[0] in ('#', '\n', '\r', ' '):
        continue

      text = line.rstrip ('\r\n')
      if text[0] != '\t':
        if text[:2] == 'C ':
          parsing_mode = 'class'
        else:
          parsing_mode = 'device'

      if parsing_mode == 'device':
        if text[0:2] == '\t\t':
          sub_vendor = int (text[2:6], 16)
          sub_device = int (text[7:11], 16)
          sub_name = text[13:]
          _, device_dict = pci_ids[vendor_id]
          _, sub_dict = device_dict[device_id]
          sub_dict[(sub_vendor, sub_device)] = sub_name
        elif text[0] == '\t':
          device_id = int (text[1:5], 16)
          device_name = text[7:]
          _, device_dict = pci_ids[vendor_id]
          device_dict[device_id] = (device_name, {})
        else:
          vendor_id = int (text[:4], 16)
          vendor_name = text[6:]
          pci_ids[vendor_id] = (vendor_name, {})
      elif parsing_mode == 'class':
        if text[0] == 'C':
          class_code = int (text[2:4], 16)
          class_name = text[6:]
          pci_class[class_code] = (class_name, {})
        elif text[0:2] == '\t\t':
          prog_if = int (text[2:4], 16)
          prog_name = text[6:]
          _, sub_dict = pci_class[class_code]
          _, prog_if_dict = sub_dict[sub_class]
          prog_if_dict[prog_if] = prog_name
        elif text[0] == '\t':
          sub_class = int (text[1:3], 16)
          sub_name = text[5:]
          _, sub_dict = pci_class[class_code]
          sub_dict[sub_class] = (sub_name, {})

  return pci_ids, pci_class


_LAZY_PCIIDS_TEMPLATE = '''# pciids.py
#
# Copyright (C) 2025 - 2026 MaxWu efipy.core@gmail.com All rights reserved.
#
# License GPL V2
#
# Reference from
#   pci.ids         https://pci-ids.ucw.cz/
#
# This file is created by PciIdsParser.py. Do not edit it.
#
#  Command:
#   python PciIdsParser.py
#

import os
import pickle
from collections.abc import Mapping

_DAT_PATH = os.path.join (os.path.dirname (os.path.abspath (__file__)), {dat_name!r})

_VendorIndex = {vendor_index!r}


class LazyPciIds (Mapping):
  """Read-only lazy-loading Mapping for PCI Vendor/Device/Subsystem IDs.

  Backed by per-vendor pickle (protocol 4) blocks stored in pciids.dat.
  Fully compatible with Python 3.6.8+ and standard read-only dict API.
  """

  def __init__ (self, index, dat_path):
    self._index = index
    self._dat_path = dat_path
    self._cache = {{}}
    self._fp = None

  def _get_fp (self):
    if self._fp is None or self._fp.closed:
      self._fp = open (self._dat_path, 'rb')
    return self._fp

  def close (self):
    fp = self._fp
    self._fp = None
    if fp is not None and not fp.closed:
      fp.close ()

  def __del__ (self):
    try:
      self.close ()
    except Exception:
      pass

  def __getitem__ (self, vid):
    cached = self._cache.get (vid)
    if cached is not None:
      return cached
    entry = self._index.get (vid)
    if entry is None:
      raise KeyError (vid)
    offset, length = entry
    fp = self._get_fp ()
    fp.seek (offset)
    raw = fp.read (length)
    if len (raw) != length:
      raise EOFError (
        f'Truncated pciids.dat for VID 0x{{vid:04X}}: '
        f'expected {{length}} bytes at offset {{offset}}, got {{len (raw)}}'
      )
    val = pickle.loads (raw)
    self._cache[vid] = val
    if len (self._cache) == len (self._index):
      self.close ()
    return val

  def get (self, vid, default=None):
    cached = self._cache.get (vid)
    if cached is not None:
      return cached
    if vid not in self._index:
      return default
    return self[vid]

  def __contains__ (self, vid):
    return vid in self._index

  def __len__ (self):
    return len (self._index)

  def __iter__ (self):
    return iter (self._index)

  def keys (self):
    return self._index.keys ()

  def __repr__ (self):
    return f'LazyPciIds({{len (self._index)}} vendors, {{len (self._cache)}} cached)'


PciIds = LazyPciIds (_VendorIndex, _DAT_PATH)

PciClass = {pci_class!r}
'''


def generate_indexed_database (pci_ids, pci_class, py_path, dat_path, protocol=_PICKLE_PROTOCOL):
  """Write per-vendor pickle blocks to dat_path and lightweight index module to py_path."""
  vendor_index = {}
  offset = 0

  with open (dat_path, 'wb') as dat_fp:
    for vid in sorted (pci_ids.keys ()):
      blob = pickle.dumps (pci_ids[vid], protocol=protocol)
      length = len (blob)
      dat_fp.write (blob)
      vendor_index[vid] = (offset, length)
      offset += length

  dat_name = os.path.basename (dat_path)
  py_content = _LAZY_PCIIDS_TEMPLATE.format (
    dat_name=dat_name,
    vendor_index=vendor_index,
    pci_class=pci_class,
  )

  with open (py_path, 'w', encoding='utf-8', newline='\n') as py_fp:
    py_fp.write (py_content)

  return {
    'vendors': len (vendor_index),
    'classes': len (pci_class),
    'dat_bytes': offset,
    'py_bytes': os.path.getsize (py_path),
  }


def generate_legacy_database (pci_ids, pci_class, py_path):
  """Write legacy monolithic pciids.py (for before/after comparison)."""
  content = (
    '# pciids.py\n'
    '#\n'
    '# Copyright (C) 2025 - 2026 MaxWu efipy.core@gmail.com All rights reserved.\n'
    '#\n'
    '# License GPL V2\n'
    '#\n'
    '# Reference from\n'
    '#   pci.ids         https://pci-ids.ucw.cz/\n'
    '#\n'
    '# This file is created by PciIdsParser.py. Do not edit it.\n'
    '#\n'
    f'PciIds = {pci_ids!r}\n\n'
    f'PciClass = {pci_class!r}\n'
  )
  with open (py_path, 'w', encoding='utf-8', newline='\n') as py_fp:
    py_fp.write (content)

  return {
    'vendors': len (pci_ids),
    'classes': len (pci_class),
    'dat_bytes': 0,
    'py_bytes': os.path.getsize (py_path),
  }


def main (argv=None):
  parser = argparse.ArgumentParser (
    description='Parse pci.ids and generate indexed pciids.py + pciids.dat.'
  )
  parser.add_argument (
    '-i', '--input', default=None,
    help='Path to pci.ids (default: auto-detect pciids/pci.ids or pci.ids)'
  )
  parser.add_argument (
    '-o', '--output-dir', default=_SCRIPT_DIR,
    help='Output directory for pciids.py and pciids.dat (default: script directory)'
  )
  parser.add_argument (
    '--py', default=None,
    help='Explicit output path for pciids.py (overrides --output-dir)'
  )
  parser.add_argument (
    '--dat', default=None,
    help='Explicit output path for pciids.dat (overrides --output-dir)'
  )
  parser.add_argument (
    '--protocol', type=int, default=_PICKLE_PROTOCOL,
    help='Pickle protocol version (default: 4 for Python 3.6.8+ compatibility)'
  )
  parser.add_argument (
    '--legacy', action='store_true',
    help='Generate legacy monolithic pciids.py instead of indexed pciids.dat'
  )
  parser.add_argument (
    '-q', '--quiet', action='store_true',
    help='Suppress summary output'
  )
  args = parser.parse_args (argv)

  input_path = find_pci_ids_file (args.input)
  out_dir = os.path.abspath (args.output_dir)
  py_path = os.path.abspath (args.py) if args.py else os.path.join (out_dir, 'pciids.py')
  dat_path = os.path.abspath (args.dat) if args.dat else os.path.join (out_dir, 'pciids.dat')

  pci_ids, pci_class = parse_pci_ids (input_path)

  if args.legacy:
    stats = generate_legacy_database (pci_ids, pci_class, py_path)
    if not args.quiet:
      print (
        f'Generated legacy {py_path} ({stats["py_bytes"]:,} bytes) '
        f'[{stats["vendors"]} vendors, {stats["classes"]} classes]',
        file=sys.stderr,
      )
  else:
    stats = generate_indexed_database (
      pci_ids, pci_class, py_path, dat_path, protocol=args.protocol
    )
    if not args.quiet:
      print (
        f'Generated {py_path} ({stats["py_bytes"]:,} bytes) + '
        f'{dat_path} ({stats["dat_bytes"]:,} bytes) '
        f'[{stats["vendors"]} vendors, {stats["classes"]} classes, pickle protocol {args.protocol}]',
        file=sys.stderr,
      )

  return 0


if __name__ == '__main__':
  sys.exit (main ())
