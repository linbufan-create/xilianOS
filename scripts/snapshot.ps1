# Decode exactly one checksum-protected XOSRAM1 reply from the C2 kernel.
function ConvertFrom-XosSnapshot([string[]]$Lines, [ValidateSet('P','T','W',IgnoreCase=$false)][string]$Tag) {
  # Each plane has 160 bytes per row, including two 4-bit pixels per byte for W.
  $rows = @{ T = 30; P = 120; W = 180 }[$Tag]
  if ($Lines.Count -ne $rows + 2 -or $Lines[0] -cne "XOSRAM1 $Tag") {
    throw 'Missing or incomplete C2 readback. Check screen info and initialize the selected plane.'
  }
  $data = $Lines[1..$rows]
  if (@($data -cnotmatch '^[0-9A-F]{320}$').Count) { throw 'Malformed snapshot line' }
  $bytes = [Convert]::FromHexString(($data -join ''))
  [long]$sum = 0
  foreach ($v in $bytes) { $sum = ($sum * 33 + $v) -band 4294967295L }
  if ($Lines[-1] -cne ('END {0:X8}' -f $sum)) { throw 'Snapshot checksum mismatch' }
  return ,$bytes
}
