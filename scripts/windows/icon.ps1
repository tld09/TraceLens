# Draw the scan frame and trace with the same palette as frontend/src/style.css.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$public = Join-Path $PSScriptRoot '..\..\frontend\public'
New-Item -ItemType Directory -Force -Path $public | Out-Null
$sizes = @(16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
$images = foreach ($size in $sizes) {
    $bmp = [Drawing.Bitmap]::new($size,$size)
    $g = [Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = 'AntiAlias'
    $g.PixelOffsetMode = 'HighQuality'
    $g.ScaleTransform($size/128, $size/128)
    $tile = [Drawing.Drawing2D.GraphicsPath]::new()
    foreach ($p in @(@(2,2,180),@(72,2,270),@(72,72,0),@(2,72,90))) {
        $tile.AddArc($p[0],$p[1],54,54,$p[2],90)
    }
    $tile.CloseFigure()
    $bg = [Drawing.Drawing2D.LinearGradientBrush]::new([Drawing.Rectangle]::new(0,0,128,128),
        [Drawing.ColorTranslator]::FromHtml('#243853'), [Drawing.ColorTranslator]::FromHtml('#12151a'), 68.0)
    $g.FillPath($bg,$tile)
    $frame = [Drawing.Pen]::new([Drawing.ColorTranslator]::FromHtml('#87b6ff'),10)
    $trace = [Drawing.Pen]::new([Drawing.ColorTranslator]::FromHtml('#64d6a5'),9)
    foreach ($pen in @($frame,$trace)) {
        $pen.StartCap = 'Round'
        $pen.EndCap = 'Round'
        $pen.LineJoin = 'Round'
    }
    for ($i=0; $i -lt 4; $i++) {
        $g.DrawLine($frame,24,44,24,35)
        $g.DrawArc($frame,24,24,22,22,180,90)
        $g.DrawLine($frame,35,24,44,24)
        $g.TranslateTransform(128,0)
        $g.RotateTransform(90)
    }
    $points = foreach ($xy in @(@(22,66),@(43,66),@(56,43),@(72,85),@(85,62),@(106,62))) {
        [Drawing.Point]::new($xy[0],$xy[1])
    }
    $g.DrawLines($trace,[Drawing.Point[]]$points)
    $stream = [IO.MemoryStream]::new()
    $bmp.Save($stream,[Drawing.Imaging.ImageFormat]::Png)
    if ($size -eq 256) { [IO.File]::WriteAllBytes((Join-Path $public 'tracelens.png'),$stream.ToArray()) }
    ,$stream.ToArray()
    foreach ($item in @($bmp,$g,$stream,$tile,$frame,$trace,$bg)) { $item.Dispose() }
}
$writer = [IO.BinaryWriter]::new([IO.File]::Create((Join-Path $public 'tracelens.ico')))
try {
    $writer.Write([uint16]0)
    $writer.Write([uint16]1)
    $writer.Write([uint16]$sizes.Length)
    $offset = 6 + 16 * $sizes.Length
    for ($i=0; $i -lt $sizes.Length; $i++) {
        $n = $sizes[$i] % 256
        $writer.Write([byte[]]@($n,$n,0,0,1,0,32,0))
        $writer.Write([int]$images[$i].Length)
        $writer.Write([int]$offset)
        $offset += $images[$i].Length
    }
    foreach ($png in $images) { $writer.Write([byte[]]$png) }
} finally { $writer.Dispose() }
