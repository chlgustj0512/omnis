# Pin each composed rule program once for all five bootstrap entry points.
# The independent list also constrains the paths a rule can read and write.
@{
    Paths = @(
        @{ Input = 'seed/main.c'; Output = 'gates_front.inc' }
        @{ Input = 'bootstrap/lower/standalone.inc'; Output = 'stage/bootstrap/lower/standalone.inc' }
        @{ Input = 'targets/current/compiler.c'; Output = 'compiler.c' }
    )
    Images = @{
        'view.obc' = '9cca4ac47524ea55fbab4ec10100a57ae4ca41a68861a21ea3bf7a5b24f5062c'
        'denseview.obc' = '74842332d0f4f7d1c164234adb0516b0cbd7bbb5743f1a155f2deb3d24a64345'
        'pageview.obc' = 'b946e8ff98f0da03d5ca0f676fe4669d4b7fb8aff9d2b74d1263965a63154375'
    }
}
