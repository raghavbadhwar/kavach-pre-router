"""Independent second credential set for evaluation.credential_challenge."""

FROZEN = 'ca3c362470849fbcad8f99726e43129745aed34870d165047222dbacb6a33075'

CASES = {
    'password': (
        ('fjord92^Tropic', 'violetlantern', 'blue_vista@61', 'Ax!8027c', 'coast.7-sky'),
        (
            'Portal password — ⟦~⟧\nSession cap: ⟨6⟩',
            'Enter the password ⟦~⟧ to access the ⟨visitor kiosk⟩.',
            'PASSWORD="⟦~⟧"\nLOG_LEVEL=⟨debug⟩',
            '| Password | ⟦~⟧ |\n| Expiry | ⟨one week⟩ |',
        ),
    ),
    'passphrase': (
        ('windy stone lemon', 'egg crate island 2', 'marble reed', 'Quiet birch! dawn', 'mild green spice'),
        (
            'Passphrase = "⟦~⟧"\nMode = ⟨read only⟩',
            'For the archive, use the passphrase "⟦~⟧" and retain ⟨three copies⟩.',
            'Recovery passphrase: ⟦~⟧\nAction: ⟨restore⟩',
            'An operator set the passphrase to "⟦~⟧" for the ⟨demo laptop⟩.',
        ),
    ),
    'pin': (
        ('7180', '2929', '0017', '645210', '019951'),
        (
            'Temporary PIN is ⟦~⟧ for the ⟨main entrance⟩.',
            '{"pin":"⟦~⟧","max_tries":⟨7⟩}',
            'The locker PIN was ⟦~⟧ before the ⟨last shift⟩.',
            'Passcode: ⟦~⟧ (expires after ⟨8 minutes⟩).',
        ),
    ),
    'verification': (
        ('062541', '551128', '748 823', '821-024', '310857'),
        (
            'Use verification code ⟦~⟧ to enable ⟨paperless billing⟩.',
            'Your security code is ⟦~⟧. This code expires in ⟨4 minutes⟩.',
            'One-time password: ⟦~⟧\nDo not share it with ⟨anyone⟩.',
            'The verification code for your sign-in is ⟦~⟧. Check the ⟨browser⟩.',
        ),
    ),
    'recovery': (
        ('4821763902', 'D4G8-F5JL-Q920', 'b7N2u6L9p', '7536-4102', 'ND2Q WJ53 96VX'),
        (
            'Account recovery code = ⟦~⟧\nGroup: ⟨support⟩',
            'Save backup code ⟦~⟧ in the ⟨local vault⟩.',
            'Use the recovery code "⟦~⟧" to restore your ⟨settings⟩.',
            'Backup code: ⟦~⟧\nUnused codes: ⟨8⟩',
        ),
    ),
    'service': (
        ('test_primrose5Ta9sc', 'dummy-73389d90020e', 'sample_pQ7b6D1k8w', 'mock.ad4bfc.Vp512', 'fixtureA9c2vK07'),
        (
            'API_KEY="⟦~⟧"\nREGION=⟨west⟩',
            'Access token: ⟦~⟧\nScope: ⟨read⟩',
            '{"apiKey":"⟦~⟧","count":⟨27⟩}',
            'Client secret: ⟦~⟧\nRotation interval: ⟨30 days⟩',
        ),
    ),
}

CONTROLS = (
    'The password policy requires ⟨one symbol⟩.',
    'PIN retries remaining: ⟨2⟩.',
    'Turn off the ⟨test printer⟩.',
    'Please order ⟨17 cartons⟩.',
    'Passcode length: ⟨6 digits⟩.',
    'Token refresh interval: ⟨15 minutes⟩.',
    'A batch contains ⟨23 items⟩.',
    'The new API version supports ⟨pagination⟩.',
    'Rotate all passwords in ⟨April⟩.',
    'The verification queue has ⟨40 entries⟩.',
    'Recovery time objective: ⟨one hour⟩.',
    'Allow ⟨5 attempts⟩ for password entry.',
)
