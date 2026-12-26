#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlab.apps: research

Project code, three tiers by how widely it is shared:

    fxtlab/research/                           every project (tracking, paths, lockbox)
    fxtlab/apps/research/<group>/common/        shared code for projects within the same group
    fxtlab/apps/research/<group>/<project>/     one project; data at runs/<group>/<project>/

Code moves up a tier only when a second consumer actually needs it.

Group and project names are slugs (lowercase, digits, underscores; start with a
letter). `common` and `cli` are reserved at both levels.

-----

# **GROUPS**

Each group should define:
- `common/__init__.py`
    **GROUP**

    ```
    GROUP = group_from_module(__name__, data_dirs={
        "features": DataDir("feature tables shared by the group's projects", key=FeatureKey),
    })
    ```

Basic tree:
```
    research/
        group-id/
            __init__.py
            common/
                __init__.py
                    > defines: GROUP
            p01_project1
                __init__.py
                    > defines: PROJECT
            p02_project2
                __init__.py
                    > defines: PROJECT
            
            ...
```

-----

# **PROJECTS**

Each project should define a proper __init__.py file 



Each `project` within a given group can consist of:

- a cli: if needed, use `cli.py`
  - this isn't required if the project/example doesn't need it
  - this is only needed if you want it to be callable via...
    
    `pixi run research <group-name> <project-name> <command>`

    example:

    `pixi run research examples p00_template paths`

    
- notebook files
  - you can use whatever notebook system/format you wish
  - i've used traditional jupyterlab notebooks and marimo
  - i may try jupytext next

  
- misc output, etc

"""
