from setuptools import find_packages, setup

package_name = "mirror_pi"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/launch", ["launch/mirror.launch.py"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="MIRROR team",
    maintainer_email="team@example.com",
    description="ROS 2 nodes for the MIRROR arm (XO, Leader mirror, learn/repeat) and the accessory ESP",
    license="MIT",
    entry_points={
        "console_scripts": [
            "arm_node = mirror_pi.arm_node:main",
            "accessory_node = mirror_pi.accessory_node:main",
        ],
    },
)
