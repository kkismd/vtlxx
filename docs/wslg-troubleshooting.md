# WSLg のウィンドウが表示されない場合

## 確認した症状

Ubuntu 24.04 / WSL 2 の MesenCE と `xmessage` で、タスクバーにはアイコンが表示されるが、ウィンドウが見えなかった。WSLg のログには次のエラーがあった。

```text
rdp_allocate_shared_memory: Failed to open ... Input/output error
RDP backend: use_gfxredir = 0
```

Windows のイベントログには `WireDecoderError_DecodeW2S1InvalidData` と `0x80070490` が記録されていた。WSL の再起動と 1 画面での再実行では解消しなかった。

## 今回効果があった回避策

**実行中の WSL GUI アプリは閉じられるため、先に作業を保存する。** Windows の PowerShell で次を実行して Weston を再起動したところ、`xmessage` と Linux 版 MesenCE の両方が表示された。

```powershell
wsl.exe -d Ubuntu-24.04 --system -- sh -c 'kill $(pgrep -x weston)'
```

再発時は Ubuntu のターミナルで `xmessage "WSL GUI test"` を実行し、表示を確認できる。この方法は一時的な回避策で、再発の可能性がある。

関連報告: [WSLg issue #1456](https://github.com/microsoft/wslg/issues/1456)、[WSLg issue #1489](https://github.com/microsoft/wslg/issues/1489)。症状とログはこれらの報告に類似するが、この環境の根本原因が確定したわけではない。
