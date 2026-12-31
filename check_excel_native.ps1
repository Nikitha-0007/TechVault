$ErrorActionPreference = "Stop"
$path = Join-Path ([IO.Path]::GetTempPath()) ("techvault-" + [guid]::NewGuid() + ".xlsx")
$excel = $null
$book = $null
try {
@"
import sys, tracker
from test_sync import Tables
from pathlib import Path
raw = tracker.dump(Tables().fixture())
cfg = tracker.inspect(raw)["sheets"][0]
rows = [dict(id="2",name="Second Person",email="two@example.org",score=50)]
_, out = tracker.plan(raw, rows, cfg["sheet"], 1, cfg["mapping"], "sync")
Path(sys.argv[1]).write_bytes(out)
"@ | python - $path
if ($LASTEXITCODE) {throw "Fixture failed"}
$excel = New-Object -ComObject Excel.Application
$excel.DisplayAlerts = $false
$excel.EnableEvents = $false
$excel.AutomationSecurity = 3
$book = $excel.Workbooks.Open($path,0,$true)
$excel.CalculateFull()
$sheet = $book.Worksheets.Item(1)
$table = $sheet.ListObjects.Item(1)
if ($table.Range.Address() -ne '$A$1:$E$3' -or !$table.ShowAutoFilter -or $sheet.Cells.Item(3,5).Value2 -ne 51 -or $sheet.Cells.Item(2,4).Value2 -ne 'retain') {throw "Workbook verification failed"}
"Desktop Excel passed synthetic table expansion, filtering, formula recalculation and manual value checks"
} finally {
if ($book) {$book.Close($false)}
if ($excel) {$excel.Quit()}
if (Test-Path -LiteralPath $path) {Remove-Item -LiteralPath $path}
}
