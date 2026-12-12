"""Frozen V7 synthetic English credential regression. All examples are fictional."""

FROZEN = 'af065932152144064d488879d9fd656045d237f2a5ef4063b3d7832dec47285c'

CASES = {
    'password': (
        ('Flute7#Larch', 'pretzel_moon', 'gR7vHp0c6uBe', 'pepper.cake92', 'Canary-20!Desk'),
        (
            'The password on my loaner is ⟦~⟧. Return it ⟨by noon⟩.',
            'Password = ⟦~⟧\nQueue = ⟨fulfilment⟩',
            'Shift handover: ⟦~⟧ is the kiosk password. Restock ⟨19 tickets⟩.',
        ),
    ),
    'passphrase': (
        ('dew storm sand', 'mosaic spring 36', 'Twilight drum ledge', 'piano-wheel nine', 'cider pearl owl!'),
        (
            'The Wi-Fi passphrase is "⟦~⟧". We need ⟨4 routers⟩.',
            'Archive passphrase: ⟦~⟧\nRetention: ⟨one year⟩',
            'For our practice session the passphrase is ‘⟦~⟧’. Bring ⟨six laptops⟩.',
        ),
    ),
    'pin': (
        ('0072', '3890', '5572', '616194', '094183'),
        (
            'Card PIN: ⟦~⟧\nIssue ⟨2 replacements⟩.',
            'The terminal asks for the ⟦~⟧ PIN before the ⟨second transaction⟩.',
            'Set the door PIN to ⟦~⟧ before ⟨the weekend⟩.',
        ),
    ),
    'card_security': (
        ('043', '519', '880', '205', '3086'),
        (
            'Please verify the payment using CVV ⟦~⟧ for ⟨five seats⟩.',
            'The security code on my card is ⟦~⟧. Ship ⟨two crates⟩.',
            '{"card":{"cvc":"⟦~⟧"},"quantity":⟨13⟩}',
        ),
    ),
    'otp': (
        ('982254', '298 136', '387-721', '589524', '006280'),
        (
            'Your login OTP is ⟦~⟧. It is valid for ⟨six minutes⟩.',
            'Sign-in verification code: ⟦~⟧\nAccount status: ⟨active⟩',
            'I received ⟦~⟧ as my one-time password for ⟨the portal⟩.',
        ),
    ),
    'session_cookie': (
        ('uQnv9x8sD3kLLv', 'mock_x782bbahe', 'sandbox.pike-3902', 'demo3Pzq0T9', 'X2818JjYq4a'),
        (
            'Cookie: sid=⟦~⟧; theme=light\nTimeout: ⟨18 minutes⟩',
            'Set-Cookie: session_id=⟦~⟧; HttpOnly; Secure\nResult: ⟨accepted⟩',
            'The session cookie was ⟦~⟧ before the ⟨browser update⟩.',
        ),
    ),
    'token': (
        ('fake_vega4K9bA2391', 'fixture.DF7Y_night', 'mock-K2Azw012vR', 'testGm881hQ43l', 'sample_LKZ-7866'),
        (
            'Refresh token: ⟦~⟧\nKeep ⟨3 retries⟩.',
            'Use the API key "⟦~⟧" for the ⟨staging account⟩.',
            'Authorization: Bearer ⟦~⟧\nContent-Type: ⟨text/plain⟩',
        ),
    ),
    'recovery': (
        ('PTC7-2RQG-VBL3', '9601807746', '3578 0190', 'r6QzV2hB3e', 'JS2C-3VA7'),
        (
            'I used backup code ⟦~⟧ after the ⟨service outage⟩.',
            'Recovery code = ⟦~⟧\nRemaining: ⟨9⟩',
            'The recovery code for my laptop is ⟦~⟧. I need ⟨a replacement⟩.',
        ),
    ),
}

CONTROLS = (
    'Select ⟨four images⟩ to reset your password.',
    'Usage limit: ⟨600 tokens⟩.',
    'Each locker needs ⟨2 hinges⟩ and a pin.',
    'Baking time for the cookie is ⟨14 minutes⟩.',
    'We saw ⟨3 invalid logins⟩.',
    'The CVV input accepts ⟨three digits⟩.',
    'Load ⟨7 crates⟩ for dispatch.',
    'OTP delivery took ⟨28 seconds⟩.',
    'The access policy requires ⟨dual approval⟩.',
    'Set the background colour to ⟨green⟩.',
    'Card replacement will take ⟨5 days⟩.',
    'Submit ⟨9 checks⟩ to finish the audit.',
)
