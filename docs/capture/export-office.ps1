# DOCX·PPTX를 설치된 Word·PowerPoint로 열어 PDF로 내보낸다(글꼴 포함, 책갈피 포함).
# Word는 목차·쪽 번호 필드를 갱신한 뒤 DOCX도 다시 저장한다.
# 사용: pwsh docs/capture/export-office.ps1 -Docx <docx> -Pptx <pptx>
param([string]$Docx, [string]$Pptx)
$ErrorActionPreference = 'Stop'
if ($Docx) {
  $path = (Resolve-Path $Docx).Path
  $word = New-Object -ComObject Word.Application
  $word.Visible = $false
  try {
    $doc = $word.Documents.Open($path)
    $doc.EmbedTrueTypeFonts = $true
    $doc.Fields.Update() | Out-Null
    # 목차 필드가 만드는 탭·공백이 테마 글꼴(Calibri)로 들어가 PDF에 섞이므로 목차 범위를 본 서체로 맞춘다
    foreach ($t in $doc.TablesOfContents) { $t.Update(); $t.Range.Font.Name = 'Malgun Gothic' }
    $doc.Fields.Update() | Out-Null
    $doc.Save()
    $pdf = [IO.Path]::ChangeExtension($path, '.pdf')
    # 17 = wdExportFormatPDF, CreateBookmarks 1 = 제목 기준 책갈피
    $doc.ExportAsFixedFormat($pdf, 17, $false, 0, 0, 0, 0, 0, $true, $true, 1, $true, $true, $false)
    $doc.Close()
    "PDF: $pdf"
  } finally { $word.Quit() }
}
if ($Pptx) {
  $path = (Resolve-Path $Pptx).Path
  $ppt = New-Object -ComObject PowerPoint.Application
  try {
    $pres = $ppt.Presentations.Open($path, $true, $false, $false)
    $pdf = [IO.Path]::ChangeExtension($path, '.pdf')
    $pres.SaveAs($pdf, 32)  # 32 = ppSaveAsPDF
    $dir = Join-Path ([IO.Path]::GetDirectoryName($path)) ('render_' + [IO.Path]::GetFileNameWithoutExtension($path))
    New-Item -ItemType Directory -Force $dir | Out-Null
    $pres.Export($dir, 'PNG', 1600, 900)
    $pres.Close()
    "PDF: $pdf"; "PNG: $dir"
  } finally { $ppt.Quit() }
}
