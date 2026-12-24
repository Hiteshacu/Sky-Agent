# Maple Studio: a small real Windows program that nobody knows, for practice/unknown_program.py. What is set in it stands in the file $args[0].
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()
$out = $args[0]
function Told($x) { Add-Content -Path $out -Value $x -Encoding utf8 }
$set = @{ cut = 'C2'; across = $false }
$form = New-Object Windows.Forms.Form -Property @{ Text = 'Untitled - Maple Studio'; Width = 900; Height = 620; StartPosition = 'Manual'; Left = 40; Top = 30 }
$note = New-Object Windows.Forms.Label -Property @{ Left = 20; Top = 520; Width = 800; Height = 30; Text = 'Ready.' }
$form.Controls.Add($note)
function Leaf {
    $d = New-Object Windows.Forms.Form -Property @{ Text = 'Leaf'; Width = 420; Height = 260; StartPosition = 'CenterParent'; FormBorderStyle = 'FixedDialog'; MaximizeBox = $false; MinimizeBox = $false }
    $l = New-Object Windows.Forms.Label -Property @{ Text = 'Cut:'; Left = 20; Top = 24; Width = 60 }
    $c = New-Object Windows.Forms.ComboBox -Property @{ Left = 90; Top = 20; Width = 160; DropDownStyle = 'DropDownList'; AccessibleName = 'Cut' }
    'C1', 'C2', 'C3', 'C4', 'C5' | ForEach-Object { [void]$c.Items.Add($_) }
    $c.SelectedItem = $set.cut
    $a = New-Object Windows.Forms.CheckBox -Property @{ Text = 'Across the loom'; Left = 90; Top = 64; Width = 200; Checked = $set.across }
    $k = New-Object Windows.Forms.Button -Property @{ Text = 'Keep'; Left = 90; Top = 130; Width = 90; DialogResult = 'OK' }
    $x = New-Object Windows.Forms.Button -Property @{ Text = 'Leave'; Left = 200; Top = 130; Width = 90; DialogResult = 'Cancel' }
    $d.Controls.AddRange(@($l, $c, $a, $k, $x))
    if ($d.ShowDialog($form) -eq 'OK') {
        $set.cut = $c.SelectedItem; $set.across = $a.Checked
        Told "leaf $($set.cut)|$($set.across.ToString().ToLower())"
        $note.Text = "The leaf is $($set.cut)" + $(if ($set.across) { ', across the loom' } else { '' }) + ' now.'
    }
}
$bar = New-Object Windows.Forms.MenuStrip
$menus = [ordered]@{ Canvas = 'New', 'Bring in...', 'Send out...'; Trace = 'Step back', 'Lift', 'Drop'; Stock = 'Leaf...', 'Grain...', 'Trays...'; Loom = 'Threads', 'Knots', 'Wind up'; Mirror = 'Closer', 'Further', 'Whole'; Aid = 'Tips', 'About' }
foreach ($name in $menus.Keys) {
    $m = New-Object Windows.Forms.ToolStripMenuItem $name
    foreach ($item in $menus[$name]) {
        $i = New-Object Windows.Forms.ToolStripMenuItem $item
        $i.add_Click({ param($s) Told "item $($s.Text)"; if ($s.Text -eq 'Leaf...') { Leaf } else { $note.Text = "$($s.Text) is done." } })
        [void]$m.DropDownItems.Add($i)
    }
    [void]$bar.Items.Add($m)
}
$form.Controls.Add($bar); $form.MainMenuStrip = $bar
Told 'open'
[void]$form.ShowDialog()
