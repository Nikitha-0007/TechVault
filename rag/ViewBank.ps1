$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
. D:\TechVault\rag\live.ps1
$env:TECHVAULT_DATABASE="postgresql://tv_jobs:$(Read-VaultLocalSecret worker)@127.0.0.1:55462/techvault"
$data=& $python -B -m rag.view_bank
if($LASTEXITCODE){throw 'Connection failed'}
$records=$data | ConvertFrom-Json
$form=New-Object Windows.Forms.Form
$form.Text="TechVault | PostgreSQL | techvault | $($records.rows.Count) candidates | $($records.tables.Count) tables | Read-only"
$form.WindowState='Maximized'
$form.Font=New-Object Drawing.Font('Segoe UI',10)
$tabs=New-Object Windows.Forms.TabControl
$tabs.Dock='Fill'
$form.Controls.Add($tabs)
function Add-RecordGrid($title,$rows,$fields){
 $tab=New-Object Windows.Forms.TabPage
 $tab.Text="$title ($($rows.Count))"
 $tabs.TabPages.Add($tab)
 $dt=New-Object Data.DataTable
 foreach($f in $fields){[void]$dt.Columns.Add($f)}
 foreach($item in $rows){$row=$dt.NewRow();foreach($f in $fields){$row[$f]=[string]$item.$f};$dt.Rows.Add($row)}
 $grid=New-Object Windows.Forms.DataGridView
 $grid.Dock='Fill';$grid.ReadOnly=$true;$grid.AllowUserToAddRows=$false;$grid.AllowUserToDeleteRows=$false
 $grid.RowHeadersVisible=$false;$grid.SelectionMode='FullRowSelect';$grid.DataSource=$dt
 $grid.AlternatingRowsDefaultCellStyle.BackColor=[Drawing.Color]::AliceBlue
 $grid.RowTemplate.Height=29;$grid.AutoSizeColumnsMode='DisplayedCells'
 $tab.Controls.Add($grid)
 $box=New-Object Windows.Forms.TextBox
 $box.Dock='Top'
 $tab.Controls.Add($box)
 $label=New-Object Windows.Forms.Label
 $label.Text='Search all columns below. Clear the search to show all rows. Click a column heading to sort.'
 $label.Dock='Top';$label.Height=30
 $tab.Controls.Add($label)
 $box.Add_TextChanged({
 $v=$box.Text.Replace("'","''").Replace("[","[[]").Replace("*","[*]").Replace("%","[%]")
 $dt.DefaultView.RowFilter=if(!$v){''}else{($fields | ForEach-Object {"[$_] LIKE '%$v%'"}) -join ' OR '}
 $label.Text="Search all columns    |    $($dt.DefaultView.Count) matching rows"
 }.GetNewClosure())
}
Add-RecordGrid 'Candidates' $records.rows @('Name','Email','Status','Designation','Company','Location','Years','Source','Candidate ID','Skills','Organization','Actor','Created (Unix)')
Add-RecordGrid 'Tables' $records.tables @('Schema','Table','Columns')
$form.Add_Shown({$form.Activate()})
[void]$form.ShowDialog()

