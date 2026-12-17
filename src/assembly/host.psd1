# Pin each composed rule program once for all five bootstrap entry points.
# The independent list also constrains the paths a rule can read and write.
@{
    Paths = @(
        @{ Input = 'seed/main.c'; Output = 'gates_front.inc' }
        @{ Input = 'seed/circuit.inc'; Output = 'gates_net.inc' }
        @{ Input = 'bootstrap/lower/standalone.inc'; Output = 'stage/bootstrap/lower/standalone.inc' }
        @{ Input = 'bootstrap/portable/wiring_seed.h'; Output = 'stage/seed/main.c' }
        @{ Input = 'bootstrap/portable/board.inc'; Output = 'stage/bootstrap/portable/board.inc' }
        @{ Input = 'bootstrap/lower/expr_link.c'; Output = 'stage/bootstrap/lower/expr_link.c' }
        @{ Input = 'bootstrap/portable/board.c'; Output = 'stage/bootstrap/portable/board.c' }
        @{ Input = 'targets/current/compiler.c'; Output = 'compiler.c' }
    )
    Images = @{
        'view.obc' = '26fbb5cc7c7dd72841e4fa9357a1c8db1f2964f407ca8d9f6d394e7a7f09e4e7'
        'stateview.obc' = '5845b793ff863228d1f8a53fca22592239a1799915a2528c4d92588186fe4538'
        'romview.obc' = '3b2a2e73f7e71ded5c3094de9ae5a6407a15989bb26f11ce11e3dfc90b97d82a'
        'denseview.obc' = 'c432fef9061ad20df3ffeac40da5100a2ebc49e24bb0ce68b82101c9c48a8444'
        'pageview.obc' = '24fe319bffdc622171cad8b5138a0884664be46927f1d9dad5eecb6f94ebeefc'
    }
}
