import sys
from setuptools import setup, Extension, find_packages

windows = sys.platform == "win32"
setup(
    packages=find_packages("python"),
    package_dir={"": "python"},
    ext_modules=[
        Extension(
            "elink._native",
            sources=[
                "src/ELink.cpp",
                "platforms/desktop/DesktopELink.cpp",
                "bindings/python/module.cpp",
            ],
            include_dirs=["src", "platforms/desktop"],
            language="c++",
            extra_compile_args=["/std:c++17", "/EHsc", "/O2"] if windows else ["-std=c++17", "-pthread", "-O2"],
            extra_link_args=[] if windows else ["-pthread"],
            libraries=["ws2_32"] if windows else [],
        )
    ],
)
