from setuptools import Extension, setup
from setuptools.command.build_ext import build_ext
import tarfile
import requests
import subprocess
import os
import shutil

try:
    from Cython.Build import cythonize
    import Cython.Compiler.Options

    # This will tell Cython to generate annotated html files for every pyx file
    Cython.Compiler.Options.annotate = False
    CYTHON_AVAILABLE = True
except ImportError:
    print("Cython not found: Installing without Cython")
    CYTHON_AVAILABLE = False

# If set to False, it will use c files instead of pyx files.
# IMPORTANT: The c files have to already exist before this works!
USE_CYTHON = True

# Setup the file extensions
SOURCE_EXTENSION = ".pyx" if CYTHON_AVAILABLE and USE_CYTHON else ".c"

# Path to this file's directory
CURR_DIR = os.path.dirname(os.path.realpath(__file__))

# Relative extension source paths for setuptools wheel builds
EXT_FILES_PATH = os.path.join("ethics", "extensions")

# ====== CUDD ======
# URL to a CUDD mirror on github
CUDD_URL = (
    "https://sourceforge.net/projects/cudd-mirror/files/cudd-3.0.0.tar.gz/download"
)

# Path to the directory that will contain the cudd C library
CUDD_DIR = os.path.join(CURR_DIR, "cudd-3.0.0/")

# The include directories needed to use CUDD
CUDD_INCLUDE = [
    os.path.join(CUDD_DIR, dir_name)
    for dir_name in [".", "cudd", "epd", "mtr", "st", "util"]
]

# The name of the CUDD library
CUDD_LIB = ["cudd"]

# The links needed to use CUDD
CUDD_LINKS = [os.path.join(CUDD_DIR, dir_name) for dir_name in ["cudd/.libs"]]

# Some extra compile arguments
# These are taken from https://github.com/tulip-control/dd/blob/master/download.py
CUDD_COMPILE_ARGUMENTS = [
    "-fPIC",
    "-std=c99",
    "-DBSD",
    "-DHAVE_IEEE_754",
    "-mtune=native",
    "-pthread",
    "-fwrapv",
    "-fno-strict-aliasing",
    "-Wall",
    "-W",
    "-O3",
]
# ====== ======


class BuildExtWrapper(build_ext):
    def run(self):
        self._setup_cudd()
        super().run()

    def _setup_cudd(self):
        self._download_cudd()
        self._configure_cudd()
        self._make_cudd()

    def _download_cudd(self):
        """Download and extract CUDD if not already available."""
        configure_path = os.path.join(CUDD_DIR, "configure")
        header_path = os.path.join(CUDD_DIR, "cudd", "cudd.h")

        if os.path.isfile(configure_path) and os.path.isfile(header_path):
            print("CUDD already downloaded.")
            return

        if os.path.isdir(CUDD_DIR):
            print("Incomplete CUDD directory detected. Removing...")
            shutil.rmtree(CUDD_DIR)

        print("Downloading CUDD...")
        archive_path = os.path.join(CURR_DIR, "cudd-3.0.0.tar.gz")
        response = requests.get(CUDD_URL, timeout=120)
        response.raise_for_status()

        with open(archive_path, "wb") as file:
            file.write(response.content)

        with tarfile.open(archive_path, "r:gz") as archive:
            archive.extractall(path=CURR_DIR, filter="data")

        os.remove(archive_path)

    def _configure_cudd(self):
        """Configure CUDD before compilation."""
        print("Configuring CUDD...")
        subprocess.run(
            [
                "./configure",
                "CFLAGS=-fPIC -std=c99",
                "--disable-shared",
                "--enable-static",
            ],
            cwd=CUDD_DIR,
            check=True,
        )

    def _make_cudd(self):
        """Compile CUDD."""
        print("Compiling CUDD...")
        subprocess.run(["make", "-j4"], cwd=CUDD_DIR, check=True)


MHS_EXTENSION = Extension(
    name="ethics.extensions.mhs",
    sources=[os.path.join(EXT_FILES_PATH, "mhs" + SOURCE_EXTENSION)],
    libraries=CUDD_LIB,
    include_dirs=CUDD_INCLUDE,
    library_dirs=CUDD_LINKS,
    extra_compile_args=CUDD_COMPILE_ARGUMENTS,
)

PARSER_EXTENSION = Extension(
    name="ethics.extensions.parser",
    sources=[os.path.join(EXT_FILES_PATH, "parser" + SOURCE_EXTENSION)],
    libraries=CUDD_LIB,
    include_dirs=CUDD_INCLUDE,
    library_dirs=CUDD_LINKS,
    extra_compile_args=CUDD_COMPILE_ARGUMENTS,
)

SAT_EXTENSION = Extension(
    name="ethics.extensions.sat",
    sources=[os.path.join(EXT_FILES_PATH, "sat" + SOURCE_EXTENSION)],
    libraries=CUDD_LIB,
    include_dirs=CUDD_INCLUDE,
    library_dirs=CUDD_LINKS,
    extra_compile_args=CUDD_COMPILE_ARGUMENTS,
)

OLD_MHS_EXTENSION = Extension(
    name="ethics.extensions.mhsModule",
    sources=["ethics/extensions/mhsModule.cpp"],
    extra_compile_args=["-std=c++11"],
    extra_link_args=["-std=c++11"],
)

# SETUP
EXTENSIONS = [MHS_EXTENSION, PARSER_EXTENSION, OLD_MHS_EXTENSION, SAT_EXTENSION]
EXT_MODULES = cythonize(EXTENSIONS) if CYTHON_AVAILABLE and USE_CYTHON else EXTENSIONS

setup(
    name="ethics",
    version="0.22.3",
    description=("A python toolbox for ethical reasoning."),
    author="Felix Lindner",
    author_email="info@hera-project.com",
    url="http://www.hera-project.com",
    py_modules=[
        "ethics.plans.semantics",
        "ethics.plans.principles",
        "ethics.plans.concepts",
        "ethics.plans.planner",
        "ethics.language",
        "ethics.cam.semantics",
        "ethics.cam.principles",
        "ethics.tools",
        "ethics.verbalizer",
        "ethics.explanations",
        "ethics.solver",
        "ethics.primes",
        "ethics.argumentation",
    ],
    packages=["ethics.extensions"],
    zip_safe=False,  # Cython documentation recommends this when using cythonize()
    install_requires=["PyYAML", "pyeda"],
    cmdclass={"build_ext": BuildExtWrapper},  # Custom native build steps
    ext_modules=EXT_MODULES,
)
