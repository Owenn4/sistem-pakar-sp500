# Ekspor Laporan_Akhir_UAS_Sistem_Pakar_IEEE.docx ke PDF memakai Microsoft Word (COM).
# Jalankan dari root repo:  powershell -ExecutionPolicy Bypass -File docs\export_pdf.ps1
$ErrorActionPreference = "Stop"
$docx = Join-Path $PSScriptRoot "Laporan_Akhir_UAS_Sistem_Pakar_IEEE.docx"
$pdf = Join-Path $PSScriptRoot "Laporan_Akhir_UAS_Sistem_Pakar_IEEE.pdf"

$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open($docx, $false, $true)
    $doc.Fields.Update() | Out-Null
    $pages = $doc.ComputeStatistics(2)  # wdStatisticPages
    $doc.ExportAsFixedFormat($pdf, 17)  # wdExportFormatPDF
    $doc.Close(0)
    Write-Output "PDF -> $pdf ($pages halaman)"
}
finally {
    $word.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
}
