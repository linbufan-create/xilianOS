# SPDX-License-Identifier: GPL-3.0-only
"""Preserve the original command line for the vercmp recipe."""
from makepkg_xos import VERCMP, main


if __name__ == "__main__":
    main(VERCMP)
