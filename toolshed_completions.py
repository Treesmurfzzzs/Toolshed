#!/usr/bin/env python3
"""Generate shell completions for toolshed.py"""

import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agents.runtime.toolshed_runtime import discover_skills

SKILLS = list(discover_skills().keys())
SUBCOMMANDS = ["list", "check", "run", "deploy", "undeploy", "hooks", "launch"]

def bash_completion():
    """Generate bash completion script"""
    skills_str = " ".join(SKILLS)
    subs = " ".join(SUBCOMMANDS)
    return f"""# Toolshed bash completion
# Source this file or add to ~/.bashrc

_toolshed() {{
    local cur prev opts
    COMPREPLY=()
    cur="${{COMP_WORDS[COMP_CWORD]}}"
    prev="${{COMP_WORDS[COMP_CWORD-1]}}"

    case "${{prev}}" in
        run)
            COMPREPLY=( $(compgen -W "{skills_str}" -- ${{cur}}) )
            return 0
            ;;
        deploy|undeploy)
            COMPREPLY=( $(compgen -W "{skills_str}" -- ${{cur}}) )
            return 0
            ;;
        hooks)
            COMPREPLY=( $(compgen -W "install uninstall status" -- ${{cur}}) )
            return 0
            ;;
        *)
            ;;
    esac

    if [[ ${{COMP_CWORD}} -eq 1 ]]; then
        COMPREPLY=( $(compgen -W "{subs}" -- ${{cur}}) )
        return 0
    fi
}}

complete -F _toolshed toolshed
complete -F _toolshed python toolshed.py
"""

def zsh_completion():
    """Generate zsh completion script"""
    skills_str = " ".join(SKILLS)
    subs = " ".join(SUBCOMMANDS)
    return f"""# Toolshed zsh completion
# Save as _toolshed in fpath

#compdef toolshed

_toolshed() {{
    local context state state_descr line
    declare -A opt_args

    _arguments -C \\
        '1: :({subs})' \\
        '*::arg:->args'

    case $state in
        (args)
            case $line[1] in
                run|deploy|undeploy)
                    _values 'skills' {skills_str}
                    ;;
                hooks)
                    _values 'actions' install uninstall status
                    ;;
            esac
            ;;
    esac
}}

_toolshed "$@"
"""

def fish_completion():
    """Generate fish completion script"""
    skills_str = " ".join(SKILLS)
    subs = " ".join(SUBCOMMANDS)
    return f"""# Toolshed fish completion
# Save as toolshed.fish in completions dir

complete -c toolshed -n "__fish_use_subcommand" -f
complete -c toolshed -n "__fish_seen_subcommand_from list check run deploy undeploy hooks launch" -f

complete -c toolshed -n "__fish_seen_subcommand_from run" -f -a "{skills_str}"
complete -c toolshed -n "__fish_seen_subcommand_from deploy" -f -a "{skills_str}"
complete -c toolshed -n "__fish_seen_subcommand_from undeploy" -f -a "{skills_str}"
complete -c toolshed -n "__fish_seen_subcommand_from hooks" -f -a "install uninstall status"
"""

def powershell_completion():
    """Generate PowerShell completion script"""
    skills_str = ", ".join(f'"{s}"' for s in SKILLS)
    subs = ", ".join(f'"{s}"' for s in SUBCOMMANDS)
    return f"""# Toolshed PowerShell completion
# Add to $PROFILE or run directly

Register-ArgumentCompleter -Native -CommandName 'toolshed' -ScriptBlock {{
    param($commandName, $wordToComplete, $cursorPosition)

    $subcommands = @({subs})
    $skills = @({skills_str})

    $words = $commandName -split '\s+'
    if ($words.Count -eq 1) {{
        $subcommands | Where-Object {{ $_ -like "$wordToComplete*" }} | ForEach-Object {{
            [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
        }}
        return
    }}

    $sub = $words[1]
    switch ($sub) {{
        'run' {{ $skills }}
        'deploy' {{ $skills }}
        'undeploy' {{ $skills }}
        'hooks' {{ 'install', 'uninstall', 'status' }}
    }} | Where-Object {{ $_ -like "$wordToComplete*" }} | ForEach-Object {{
        [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
    }}
}}

# Also for 'python toolshed.py'
Register-ArgumentCompleter -Native -CommandName 'python' -ScriptBlock {{
    param($commandName, $wordToComplete, $cursorPosition)
    if ($commandName -like '*toolshed.py') {{
        # Same logic as above
    }}
}}
"""

def main():
    parser = argparse.ArgumentParser(description="Generate shell completions for toolshed")
    parser.add_argument("shell", choices=["bash", "zsh", "fish", "powershell", "all"])
    parser.add_argument("--output", "-o", help="Output file (default: stdout)")
    args = parser.parse_args()

    generators = {
        "bash": bash_completion,
        "zsh": zsh_completion,
        "fish": fish_completion,
        "powershell": powershell_completion,
    }

    if args.shell == "all":
        for shell, gen in generators.items():
            ext = {"bash": "bash", "zsh": "zsh", "fish": "fish", "powershell": "ps1"}[shell]
            out = args.output or f"toolshed_completion.{ext}"
            Path(out).write_text(gen(), encoding="utf-8")
            print(f"Generated {out}")
    else:
        content = generators[args.shell]()
        if args.output:
            Path(args.output).write_text(content, encoding="utf-8")
            print(f"Generated {args.output}")
        else:
            print(content)


if __name__ == "__main__":
    main()