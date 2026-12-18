# Direct plans select only these checked-in sources. The older three
# images identify prepared stages for the variant replay commands.
@{
    Plan = '6a9a0efde22234a8136f79f8375b31d15099127723a62dbeb5511139bd9bd03a'
    PagePlan = '06ab66c16ece5a038d871829701d215fb8831b3bfef85dd6ba1e2c53d51c57e1'
    Paths = @{
        host = 'targets/current/compiler.c','seed/main.c','bootstrap/lower/standalone.inc',
               'bootstrap/portable/readback_words.inc','bootstrap/portable/readback_imports.inc','assembly/doctor.inc'
        dense = 'dense/flat_list.inc','dense/dense_list.inc'
        pages = 'dense/flat_list.inc','pages/page_tree.inc'
    }
    Images = @{
        'view.obc' = '9cca4ac47524ea55fbab4ec10100a57ae4ca41a68861a21ea3bf7a5b24f5062c'
        'denseview.obc' = '74842332d0f4f7d1c164234adb0516b0cbd7bbb5743f1a155f2deb3d24a64345'
        'pageview.obc' = 'b946e8ff98f0da03d5ca0f676fe4669d4b7fb8aff9d2b74d1263965a63154375'
    }
}
