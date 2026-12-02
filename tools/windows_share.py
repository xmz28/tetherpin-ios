"""Manage the dedicated TetherPin share through Windows SMB."""
import base64
import os
from pathlib import Path

import win32api
import win32con
import win32event
import win32net
import win32process
from pywintypes import error as Win32Error
from win32com.shell import shell, shellcon

SHARE_NAME = "TetherPin"
OWNER = "TetherPin managed SMB share"
RULE = "TetherPin-SMB-LAN"


def share_enabled():
    try:
        share = win32net.NetShareGetInfo(None, SHARE_NAME, 1)
    except Win32Error as error:
        return False if error.winerror == 2310 else None
    return share.get("remark") == OWNER or None


def share_account():
    return win32api.GetUserNameEx(win32con.NameSamCompatible)


def quoted(value):
    return "'" + str(value).replace("'", "''") + "'"


def share_script(folder, account, enable):
    script = f"""
$ErrorActionPreference = 'Stop'
$name = {quoted(SHARE_NAME)}
$folder = {quoted(folder)}
$owner = {quoted(OWNER)}
$rule = {quoted(RULE)}
$account = {quoted(account)}
try {{
    $share = Get-SmbShare | Where-Object Name -eq $name
    if ($share -and ($share.Path -ne $folder -or $share.Description -ne $owner)) {{
        exit 12
    }}
    $firewall = Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue
    if ($firewall -and $firewall.Description -ne $owner) {{ exit 12 }}
"""
    if enable:
        return script + """
    $created = $false
    if (-not $share) {
        New-SmbShare -Name $name -Path $folder -Description $owner -ChangeAccess $account |
            Out-Null
        $created = $true
    }
    try {
        if (-not $firewall) {
            $scope = @{
                Profile=@('Private', 'Domain')
                RemoteAddress='LocalSubnet'
                LocalPort=445
            }
            $operation = @{ Direction='Inbound'; Action='Allow'; Protocol='TCP' }
            New-NetFirewallRule -Name $rule -DisplayName 'TetherPin SMB (LAN)' @scope @operation -Description $owner | Out-Null
        }
    } catch {
        if ($created) { Remove-SmbShare -Name $name -Force }
        throw
    }
} catch { exit 13 }
exit 0
"""
    return script + """
    if ($share) { Remove-SmbShare -Name $name -Force }
    if ($firewall) { Remove-NetFirewallRule -Name $rule }
} catch { exit 13 }
exit 0
"""


def configure_share(folder, enable):
    if enable:
        folder.mkdir(parents=True, exist_ok=True)
        if folder.resolve() != folder.absolute():
            return 12
    account = share_account()
    script = share_script(folder, account, enable)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    powershell = (
        Path(win32api.GetSystemDirectory()) / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    )
    process = shell.ShellExecuteEx(
        fMask=shellcon.SEE_MASK_NOCLOSEPROCESS,
        lpVerb="runas",
        lpFile=os.fspath(powershell),
        lpParameters=f"-NoProfile -NonInteractive -EncodedCommand {encoded}",
        nShow=win32con.SW_HIDE,
    )["hProcess"]
    try:
        win32event.WaitForSingleObject(process, win32event.INFINITE)
        return win32process.GetExitCodeProcess(process)
    finally:
        process.Close()
