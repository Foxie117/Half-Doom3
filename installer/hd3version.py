"""The version of this build, shared by the installer and the launcher. The GitHub release tag is 'v' + VERSION."""
VERSION = '0.8.5-beta'
REPO = 'Foxie117/Half-Doom3'
SETUP_ASSET = 'HalfDoom3-Setup.exe'


def parse(version):
    """'v0.8.2-beta' -> ((0, 8, 2), 0); a release without a suffix sorts after its betas"""
    v = version.strip().lstrip('vV')
    core, _, suffix = v.partition('-')
    nums = []
    for part in core.split('.'):
        digits = ''.join(c for c in part if c.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums), 0 if suffix else 1


def newer(remote, local):
    return parse(remote) > parse(local)


def pretty(version):
    """'0.8.2-beta' -> '0.8.2 beta'"""
    return version.lstrip('vV').replace('-', ' ')
