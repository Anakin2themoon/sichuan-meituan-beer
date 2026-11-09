param([Parameter(Mandatory=$true)][string]$InputImage)
# Offline OCR of an already validated local product screenshot. No UI actions.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$ocrTaskMethod = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1 -and
    $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Await-OcrOperation($Operation, [Type]$ResultType) {
    $ocrTask = $ocrTaskMethod.MakeGenericMethod($ResultType).Invoke($null,@($Operation))
    if (-not $ocrTask.Wait(30000)) { throw 'offline_ocr_operation_timeout' }
    return $ocrTask.Result
}
$ocrFile = Await-OcrOperation ([Windows.Storage.StorageFile]::GetFileFromPathAsync([IO.Path]::GetFullPath($InputImage))) ([Windows.Storage.StorageFile])
$ocrStream = Await-OcrOperation ($ocrFile.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
$ocrBitmap = $null
try {
    $ocrDecoder = Await-OcrOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ocrStream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $ocrBitmap = Await-OcrOperation ($ocrDecoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $ocrLanguage = [Windows.Globalization.Language]::new('zh-Hans-CN')
    $ocrEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($ocrLanguage)
    if ($null -eq $ocrEngine) { throw 'chinese_ocr_language_not_installed' }
    $ocrResult = Await-OcrOperation ($ocrEngine.RecognizeAsync($ocrBitmap)) ([Windows.Media.Ocr.OcrResult])
    $ocrLines = @()
    foreach ($ocrLine in $ocrResult.Lines) {
        $ocrWords = @()
        foreach ($ocrWord in $ocrLine.Words) {
            $ocrRect = $ocrWord.BoundingRect
            $ocrWords += @{ text=$ocrWord.Text; x=$ocrRect.X; y=$ocrRect.Y; width=$ocrRect.Width; height=$ocrRect.Height }
        }
        $ocrLines += @{text=$ocrLine.Text;words=$ocrWords}
    }
    @{width=$ocrBitmap.PixelWidth;height=$ocrBitmap.PixelHeight;language='zh-Hans-CN';lines=$ocrLines} | ConvertTo-Json -Depth 8 -Compress
} finally {
    if ($null -ne $ocrBitmap) { $ocrBitmap.Dispose() }
    $ocrStream.Dispose()
}
