cmake_minimum_required(VERSION 3.24)
project(umeko_measurement_arenas LANGUAGES C)

find_package(Python 3.12...<3.13 REQUIRED COMPONENTS Interpreter Development.Module)
Python_add_library(_measurement_arenas MODULE arenas.c)
