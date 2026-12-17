# Pin each composed rule program once for all five bootstrap entry points.
# The independent list also constrains the paths a rule can read and write.
@{
    Paths = @(
        @{ Input = 'seed/main.c'; Output = 'gates_front.inc' }
        @{ Input = 'bootstrap/lower/standalone.inc'; Output = 'stage/bootstrap/lower/standalone.inc' }
        @{ Input = 'bootstrap/lower/expr_link.c'; Output = 'stage/bootstrap/lower/expr_link.c' }
        @{ Input = 'targets/current/compiler.c'; Output = 'compiler.c' }
    )
    Images = @{
        'view.obc' = '95bfbe1792027a22dc9ca1a5579550f0244d1d155c8210ba989af2660639593e'
        'stateview.obc' = 'd01776f78e2a82797daee8a944b6efa19f6436a52595ae7ffa4c7587847edf7e'
        'romview.obc' = 'f2b6e26ebfe2addf93e3d381f744dd00d09cc2997c368b294e12c89a3b1dc2c2'
        'denseview.obc' = '72f3bf0785e8db42985f2fd463231eac334e1c0abcdecb67a3244da9555ef899'
        'pageview.obc' = '2315c8ec6f1844fbc288f520788fdece153fe23e1b6770d66113df894d969517'
    }
}
